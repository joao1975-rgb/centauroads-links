"""T058 · FR-019: previsualizadores y robots quedan marcados; una ráfaga también."""

import pytest

from app import robots
from tests.util_us4 import clics, cliente, nuevo_enlace


@pytest.mark.parametrize("ua", [
    "facebookexternalhit/1.1", "WhatsApp/2.23.20.0", "TelegramBot (like TwitterBot)", "Slackbot-LinkExpanding 1.0",
    "Mozilla/5.0 (compatible; Googlebot/2.1)", "curl/8.4.0", "python-requests/2.31", "", "LinkedInBot/1.0",
])
def test_user_agents_de_robots(ua):
    assert robots.es_robot(ua) is True


@pytest.mark.parametrize("ua", [
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/129.0 Safari/537.36",
])
def test_personas(ua):
    assert robots.es_robot(ua) is False


def test_rafaga_desde_una_misma_ip():
    detector = robots.Rafagas(limite=30)
    marcas = [detector.es_rafaga("190.1.1.1", ahora=100.0 + i * 0.5) for i in range(35)]
    assert marcas[:30] == [False] * 30 and all(marcas[30:])
    assert detector.es_rafaga("190.1.1.1", ahora=500.0) is False  # pasó el minuto
    assert detector.rafagas_detectadas >= 5


def test_el_clic_de_un_previsualizador_queda_marcado():
    c = cliente()
    link = nuevo_enlace(c)
    c.get(f"/{link['slug']}", headers={"user-agent": "facebookexternalhit/1.1"}, follow_redirects=False)
    c.get(f"/{link['slug']}", headers={"user-agent": "Mozilla/5.0 (iPhone) Mobile"}, follow_redirects=False)
    assert [k.es_robot for k in clics(link["id"])] == [True, False]
