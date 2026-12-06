# Chat Analyser

Chat Analyser is a real-time moderation analytics tool for live chat. It ingests chat messages via a message broker, normalises noisy text, groups repeated or similar messages, and streams live signals to a dashboard for moderators and streamers via WebSockets.

```mermaid
flowchart TD
  Client[Chat Ingestion / Replay] -->|POST /api/messages| API

  subgraph Broker
    RP[(Redpanda / Kafka)]
  end

  subgraph Backend API
    API[FastAPI Endpoint]
    Consumer[Background Consumer]
    Norm[Text Normaliser]
    Sentiment[Sentiment Analysis<br/>(rule-based / Hugging Face)]
    Cluster[Spam & Topic Aggregator]
    WS[WebSocket Broadcaster]
  end

  subgraph Client Side
    UI[React Frontend]
  end

  API -->|Produce| RP
  RP -->|Consume| Consumer
  Consumer --> Norm
  Norm --> Sentiment
  Sentiment --> Cluster
  Cluster --> WS
  WS -->|Live State| UI
```

## Features

- ingest structured chat messages with `username` and `body`
- highly durable message queuing using a Redpanda (Kafka) broker
- real-time dashboard updates via WebSockets
- normalise Unicode text and common typo patterns
- recognise keyboard-adjacent typo variants during clustering
- group near-duplicate messages into spam clusters
- group related messages into shared topic phrases without forcing them into the same spam cluster
- keep punctuation-only or otherwise low-signal messages visible in the live feed without surfacing them as spam clusters
- retry failed processing through a retry topic before routing permanently failed messages to a dead-letter topic
- attach stable message IDs so redelivered Kafka messages are processed idempotently
- expose Prometheus-compatible processing counters at `/metrics`
- classify sentiment with an explainable baseline, with optional Hugging Face transformer analysis
- show per-message sentiment labels and rolling sentiment totals in the dashboard

Sentiment analysis runs alongside normalisation and clustering. The lightweight
rule-based scorer is enabled by default and recognises common chat signals such
as emojis, capitalisation, punctuation, negation, and informal vocabulary. The
optional Hugging Face model can replace the primary label while the rule-based
result is retained for comparison.

### Pipeline

1. The backend API receives a chat message.
2. The API instantly publishes the message to the `chat_raw` Kafka topic in Redpanda.
3. A background consumer (running asynchronously inside the FastAPI event loop) pulls the message.
   - processing failures are republished to `chat_retry` up to the configured retry limit
   - messages that continue to fail are published to `chat_dead_letter`
4. The message is normalised:
   - lowercased
   - Unicode normalised
   - repeated punctuation reduced
   - common typo variants corrected
5. The message is matched to an existing spam cluster if it is similar enough to recent examples.
   - token overlap is typo-aware
   - nearby-key substitutions and transpositions are treated as similar
6. The system updates aggregate state:
   - recent message count
   - active users
   - likely spam clusters using message similarity
   - rolling spam severity based on recent repetition in the last 30 seconds
   - topic groups based on shared subject phrases
   - top topic signals based on canonical shared phrases
   - positive, negative, or neutral sentiment for each message
   - the sentiment score and analysis source (`rule-based` or `hugging-face`)
7. The backend broadcasts the updated state to all connected frontend clients via WebSockets.

### Reliability signals

- Messages carry a `message_id` and duplicate IDs are acknowledged without being counted twice.
- Processing failures are sent to `chat_retry` with `x-retry-count` and `x-last-error` headers.
- Messages that exceed `CHAT_ANALYSER_MAX_RETRIES` are sent to `chat_dead_letter` for investigation.
- `/metrics` exposes processed, retried, dead-lettered, duplicate, and failure counters.

## Dashboard signals

- `Spam Clusters` are for near-duplicate messages such as `this game sux`, `this game suxx`, and `this gaem sucks`.
- Each spam cluster also includes a rolling severity label based on how many similar messages appeared recently and how many users were involved.
- Low-signal messages such as punctuation-only bursts stay visible in `Recent Messages`, but are excluded from `Spam Clusters`.
- `Topic Groups` are broader subject buckets such as `this game` or `stream audio`. Messages can share a topic group even when they are not duplicates, for example `this game is bad` and `this game is good`.
- `Top Topics` prefer shared phrases over loose single words, so the dashboard surfaces signals like `this game` rather than filler terms.
- `Recent Sentiment` counts positive, negative, and neutral messages from the last minute.
- Each recent message displays its sentiment label, score, and analysis source.
- Failed messages are retried through `chat_retry` and then preserved in `chat_dead_letter` with retry/error headers for investigation.

## Tech stack

- FastAPI
- Redpanda (Kafka) & `confluent-kafka`
- WebSockets
- Pydantic
- Hugging Face Transformers and PyTorch (optional)
- React
- Vite

## Project structure

```text
backend/
  app/
    aggregation.py
    consumer.py
    kafka.py
    main.py
    models.py
    normalisation.py
    replay.py
    sample_data.py
    sentiment.py
    state.py
  data/
    demo_chat_replay.jsonl
  replay_chat.py
  requirements.txt
frontend/
  src/
    App.jsx
    main.jsx
    styles.css
  index.html
  package.json
  vite.config.js
```

## Run locally

### Environment variables

Copy the example env files if you want to override the default local settings:

```bash
cp backend/.env.example backend/.env
cp frontend/.env.example frontend/.env
```

The backend supports:

- `KAFKA_BOOTSTRAP_SERVERS`
- `KAFKA_TOPIC_CHAT_RAW`
- `KAFKA_TOPIC_CHAT_RETRY`
- `KAFKA_TOPIC_CHAT_DEAD_LETTER`
- `KAFKA_CONSUMER_GROUP`
- `KAFKA_AUTO_OFFSET_RESET`
- `CHAT_ANALYSER_MAX_RETRIES`
- `CHAT_ANALYSER_CORS_ORIGINS`
- `CHAT_ANALYSER_BROADCAST_DEBOUNCE_SECONDS`
- `CHAT_ANALYSER_API_BASE`
- `SENTIMENT_MODEL_ENABLED`
- `SENTIMENT_MODEL_NAME`
- `SENTIMENT_MODEL_MAX_LENGTH`

The frontend supports:

- `VITE_API_BASE`
- `VITE_WS_BASE`

Optional transformer sentiment analysis is disabled by default. To enable the
Hugging Face CardiffNLP model, install the dependencies and set:

```bash
pip install -r requirements-ml.txt
export SENTIMENT_MODEL_ENABLED=true
```

The default model is `cardiffnlp/twitter-roberta-base-sentiment-latest`. It is
trained on social-media text and predicts negative, neutral, or positive
sentiment. The model is loaded once when the first message is analysed. If it
cannot be loaded or a prediction fails, the explainable rule-based scorer
remains active.

To return to the lightweight baseline, set:

```bash
export SENTIMENT_MODEL_ENABLED=false
```

Restart the backend after changing backend environment variables. The first
transformer prediction may be slower while the model downloads and loads into
memory.

Transformer inference is currently performed in the consumer process. This is
appropriate for smaller streams, but benchmark it with your own hardware before
using it for high-volume chat; a separate inference worker or batched prediction
would be the next scaling step.
The selected sentiment, score, source, and rule-based label are included in
each processed message so the two approaches can be compared.

### 1. Start the Message Broker (Redpanda)

You must have Docker running. On macOS with Colima, start it first:

```bash
colima start
```

If the Redpanda container already exists, start it with:

```bash
docker start redpanda
```

For a new Redpanda container, use:

```bash
docker run -d \
  --name redpanda \
  -p 9092:9092 \
  docker.redpanda.com/redpandadata/redpanda:latest \
  redpanda start \
    --overprovisioned \
    --smp 1 \
    --memory 1G \
    --reserve-memory 0M \
    --node-id 0 \
    --check=false \
    --kafka-addr PLAINTEXT://0.0.0.0:9092 \
    --advertise-kafka-addr PLAINTEXT://127.0.0.1:9092
```

Check that the broker is available:

```bash
docker exec redpanda rpk cluster info
```

### 2. Start the Backend

Starting Uvicorn will simultaneously boot up the HTTP API, the WebSocket server, and the background Kafka consumer.

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Backend API: `http://127.0.0.1:8000`
Interactive Docs: `http://127.0.0.1:8000/docs`

### Frontend

Run the frontend in a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Frontend: `http://localhost:5173`

Open the frontend after both services are running. Submit a manual message or
replay a file to see the dashboard update through the Kafka consumer and
WebSocket connection.

### Replay a Chat Log

Replay a live chat file through the pipeline and watch the dashboard update.

```bash
cd backend
source .venv/bin/activate
python replay_chat.py data/demo_chat_replay.jsonl --speed 5
```

Use normal replay mode when watching the UI. Benchmark mode is intended for
throughput measurements and sends messages as quickly as possible, so it is
not a realistic live-chat demonstration.

The replay script prints a summary at the end with total messages, elapsed time, and average throughput in `msgs/sec`.

If you want a CV-safe throughput number, run the replay in benchmark mode so source timestamps are ignored and messages are sent as fast as possible:

```bash
python replay_chat.py data/demo_chat_replay.jsonl --benchmark --quiet --concurrency 16
```

That produces output like:

```text
Replay finished: 500 messages in 2.84s (176.1 msgs/sec average)
```

Supported formats:

- JSON array
- JSONL / NDJSON
- CSV

Expected fields:

- `username`
- `body`
- optional `timestamp`

If timestamps are present, the replay preserves relative timing. If they are missing, messages are sent immediately in file order.

You can also point the script at a real dataset export, as long as you map it into those fields. If your file uses different column names, pass them explicitly:

```bash
python replay_chat.py path/to/chat.csv \
  --username-field author_name \
  --body-field message_text \
  --timestamp-field created_at \
  --speed 10
```

### Evaluate Sentiment

The [Emote-Controlled Twitch dataset](https://github.com/konstantinkobs/emote-controlled)
contains 1,922 labelled Twitch comments with negative (`-1`), neutral (`0`),
and positive (`1`) labels. It is useful as an evaluation set because the
labels were assigned by three human annotators. The source repository states
that the data is not for commercial use, so keep the downloaded CSV outside
this repository and review its terms before redistribution.

Download only the labelled file into a local data directory:

```bash
mkdir -p ../chat_data
curl -L \
  https://raw.githubusercontent.com/konstantinkobs/emote-controlled/master/data/labeled_dataset.csv \
  -o ../chat_data/labeled_twitch_sentiment.csv
```

Evaluate the fast baseline:

```bash
python evaluate_sentiment.py ../chat_data/labeled_twitch_sentiment.csv
```

Evaluate both the baseline and the optional Hugging Face model:

```bash
pip install -r requirements-ml.txt
python evaluate_sentiment.py ../chat_data/labeled_twitch_sentiment.csv --model
```

Use `--limit 200` for a quick smoke test. The evaluator reports accuracy,
precision, recall, and a confusion matrix summary; it does not send the
dataset through Kafka or modify the live dashboard.

## Run tests

```bash
source backend/.venv/bin/activate
python3 -m pytest backend/tests -q
```

## API

### `GET /health`

Simple health check.

### `GET /api/summary`

Returns the current dashboard summary.

### `GET /metrics`

Returns Prometheus-compatible processing counters for local monitoring.

### `POST /api/messages`

Accepts a single chat message and publishes it to the Kafka broker:

```json
{
  "username": "demo_user",
  "body": "this project is awesome!!!"
}
```

### `POST /api/simulate?count=15`

Queues sample chat messages through the ingestion path.
