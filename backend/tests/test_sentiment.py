from app.sentiment import analyse_sentiment


def test_sentiment_handles_informal_chat_signals() -> None:
    assert analyse_sentiment("LET'S GOOOO 🔥").label == "positive"
    assert analyse_sentiment("this game is terrible!!!").label == "negative"
    assert analyse_sentiment("the stream starts at 8pm").label == "neutral"


def test_sentiment_handles_negation() -> None:
    assert analyse_sentiment("this is not good").label == "negative"
    assert analyse_sentiment("this is not bad").label == "positive"
