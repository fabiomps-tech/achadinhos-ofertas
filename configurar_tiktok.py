"""Grava TIKTOK_CLIENT_KEY e TIKTOK_CLIENT_SECRET no .env (o segredo não aparece na tela)."""
from getpass import getpass
from pathlib import Path

ENV = Path(__file__).with_name(".env")


def set_value(lines, name, value):
    for i, line in enumerate(lines):
        if line.startswith(name + "="):
            lines[i] = f"{name}={value}"
            return lines
    lines.append(f"{name}={value}")
    return lines


def main():
    key = ""
    key = next((l.split("=",1)[1].strip() for l in (ENV.read_text(encoding="utf-8").splitlines() if ENV.exists() else []) if l.startswith("TIKTOK_CLIENT_KEY=")), "") or input("Cole o Client key e aperte Enter: ").strip()
    print("Cole o Client secret (copie no TikTok, setinha ao lado de Client secret) e aperte Enter (ele não aparece na tela, é normal):")
    secret = getpass("> ").strip()
    if not key or not secret:
        print("Faltou algum valor. Rode de novo.")
        return
    lines = ENV.read_text(encoding="utf-8").splitlines() if ENV.exists() else []
    lines = set_value(lines, "TIKTOK_CLIENT_KEY", key)
    lines = set_value(lines, "TIKTOK_CLIENT_SECRET", secret)
    ENV.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Pronto! Chaves salvas (key com {len(key)} caracteres, secret com {len(secret)}).")


if __name__ == "__main__":
    main()
