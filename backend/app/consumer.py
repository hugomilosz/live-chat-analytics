import json
import asyncio
import logging
import time
from confluent_kafka import Consumer

from .config import (
    KAFKA_AUTO_OFFSET_RESET,
    KAFKA_BOOTSTRAP_SERVERS,
    KAFKA_CONSUMER_GROUP,
    KAFKA_TOPIC_CHAT_DEAD_LETTER,
    KAFKA_TOPIC_CHAT_RAW,
    KAFKA_TOPIC_CHAT_RETRY,
    CHAT_ANALYSER_MAX_RETRIES,
)
from .kafka import send_message
from .metrics import metrics
from .state import pipeline

logger = logging.getLogger("chat_analyser.consumer")

consumer = Consumer({
    "bootstrap.servers": KAFKA_BOOTSTRAP_SERVERS,
    "group.id": KAFKA_CONSUMER_GROUP,
    "auto.offset.reset": KAFKA_AUTO_OFFSET_RESET,
    "enable.auto.commit": False,
})

consumer.subscribe([KAFKA_TOPIC_CHAT_RAW, KAFKA_TOPIC_CHAT_RETRY])


def retry_count(headers: list[tuple[str, bytes]] | None) -> int:
    if not headers:
        return 0

    for key, value in reversed(headers):
        if key == "x-retry-count":
            try:
                return int(value.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                return 0
    return 0


def failure_headers(attempt: int, error: Exception) -> list[tuple[str, bytes]]:
    return [
        ("x-retry-count", str(attempt).encode("utf-8")),
        ("x-last-error", str(error)[:500].encode("utf-8", errors="replace")),
    ]


def route_failed_message(
    data: dict,
    headers: list[tuple[str, bytes]] | None,
    error: Exception,
) -> str:
    attempt = retry_count(headers) + 1
    if attempt <= CHAT_ANALYSER_MAX_RETRIES:
        metrics.increment("messages_retried")
        send_message(
            data,
            topic=KAFKA_TOPIC_CHAT_RETRY,
            headers=failure_headers(attempt, error),
        )
        return "retry"

    metrics.increment("messages_dead_lettered")
    send_message(
        data,
        topic=KAFKA_TOPIC_CHAT_DEAD_LETTER,
        headers=failure_headers(attempt, error),
    )
    return "dead-letter"


def process_message(message) -> str:
    raw_value = message.value()
    try:
        data = json.loads(raw_value.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        metrics.increment("processing_failures")
        metrics.increment("messages_dead_lettered")
        send_message(
            {"raw_payload": raw_value.decode("utf-8", errors="replace")},
            topic=KAFKA_TOPIC_CHAT_DEAD_LETTER,
            headers=failure_headers(1, error),
        )
        logger.exception("chat_message_invalid_payload")
        return "dead-letter"

    message_id = data.get("message_id")
    if pipeline.has_processed(message_id):
        metrics.increment("duplicates_skipped")
        logger.info("chat_message_duplicate", extra={"message_id": message_id})
        return "duplicate"

    started_at = time.perf_counter()
    try:
        pipeline.ingest(
            data["username"],
            data["body"],
            message_id=message_id,
        )
    except Exception as error:
        metrics.increment("processing_failures")
        logger.exception(
            "chat_message_processing_failed",
            extra={"message_id": message_id},
        )
        return route_failed_message(data, message.headers(), error)
    finally:
        metrics.add_processing_time(time.perf_counter() - started_at)

    metrics.increment("messages_processed")
    logger.info("chat_message_processed", extra={"message_id": message_id})
    return "processed"

async def run(trigger_update):
    try:
        while True:
            msg = await asyncio.to_thread(consumer.poll, 0.1)
            
            if msg is None:
                continue
            if msg.error():
                continue

            result = process_message(msg)
            consumer.commit(message=msg, asynchronous=False)

            if result == "processed":
                trigger_update()
    except asyncio.CancelledError:
        pass
    finally:
        consumer.close()
