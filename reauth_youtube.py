"""Refaz o login do YouTube numa porta fixa (8765), sem abrir o navegador sozinho."""
from google_auth_oauthlib.flow import InstalledAppFlow
from youtube_client import SCOPES

flow = InstalledAppFlow.from_client_secrets_file("youtube_client_secrets.json", SCOPES)
creds = flow.run_local_server(
    port=8765,
    open_browser=False,
    authorization_prompt_message="URL_LOGIN: {url}",
    success_message="Login do YouTube concluido. Pode fechar esta aba.",
    timeout_seconds=900,
)
with open("youtube_token.json", "w", encoding="utf-8") as f:
    f.write(creds.to_json())
print("TOKEN_OK", flush=True)
