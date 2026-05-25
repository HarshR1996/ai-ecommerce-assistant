from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    google_cloud_project: str = ""
    vertex_ai_location: str = "us-central1"
    database_url: str = ""
    redis_url: str = "redis://localhost:6379/0"
    jwt_secret_key: str = ""
    storage_backend: str = "local"
    storage_path: str = "/app/storage"
    gcs_batch_bucket: str = ""  # Required for batch/budget mode only

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


settings = Settings()
