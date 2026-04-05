from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    telegram_token: str
    anthropic_api_key: str
    webhook_url: str                        
    allowed_user_ids: list[int] = []        

    
    google_credentials_file: str = "credentials.json"  # caminho para o ficheiro da service account
    google_sheet_id: str = ""                           # ID da spreadsheet 

    class Config:
        env_file = ".env"


settings = Settings()
