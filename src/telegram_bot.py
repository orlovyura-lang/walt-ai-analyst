import json
from .security import fetch

MENU = {"📊 Анализ рынка":"scan","📈 Виртуальные сигналы":"signals","💰 Баланс":"balance",
        "💵 Профит за день":"profit","📅 Профит за неделю":"weekly","📆 Профит за месяц":"monthly",
        "📉 Статистика":"stats","📰 Новости":"news","🌐 Настроение рынка":"sentiment",
        "🔗 Подключить Walt":"connect","📂 История сделок":"history","⚙️ Настройки":"settings",
        "⏸ Пауза":"pause","▶️ Возобновить":"resume","❓ Помощь":"help"}


def api(token,method,payload):
    result = json.loads(fetch(f"https://api.telegram.org/bot{token}/{method}",payload,retry=method=="getUpdates"))
    if not result.get("ok"):
        raise RuntimeError("Ошибка Telegram")
    return result["result"]
