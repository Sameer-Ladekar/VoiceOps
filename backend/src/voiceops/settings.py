"""Settings come from the .env file, so no password is ever written in the code."""
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    auth_secret: str = Field(min_length=32)     # signs the login tokens
    login_hours: int = 12
    redis_url: str
    chats_per_minute: int = 20      # for one customer
    logins_per_minute: int = 5      # for one username
    return_days: int = 30       # a customer can return an item for this many days after delivery
    extension_days: int = 7     # extra days to pay a subscription bill

    model_url: str = "http://localhost:8080/v1"     # any server with the OpenAI chat format, such as vLLM or llama.cpp
    model_name: str = "voiceops"
    model_timeout: float = 30       # seconds to wait for one reply
    model_slots: int = 4            # chats the model works on at the same time
    model_line: int = 16            # chats that may wait for a free slot
    model_line_seconds: float = 10  # longest wait in that line

    job_tries: int = 5              # after this many failed tries, the staff get a case
    job_wait_seconds: float = 10    # wait after the first failed try. It doubles each time
    worker_sleep_seconds: float = 5  # how often the worker looks for new jobs

    voice_model: str = "base.en"    # the Whisper model that writes down what a customer says


settings = Settings()
