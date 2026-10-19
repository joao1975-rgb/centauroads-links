"""Ayudas de prueba para US4 (spec 002): enlaces únicos por prueba y lectura de clics."""

import uuid

from fastapi.testclient import TestClient

from app import main as app_main
from app import models, redirect_clics
from app.database import SessionLocal

ADMIN = {"X-Admin-Key": app_main.get_admin_password()}


def cliente():
    return TestClient(app_main.app)


def nuevo_enlace(c):
    sufijo = uuid.uuid4().hex[:10]
    r = c.post("/api/links", json={"slug": f"v-{sufijo}", "target_url": f"https://ejemplo.test/{sufijo}/v1",
                                   "name": "prueba"}, headers=ADMIN)
    assert r.status_code == 200, r.text
    return r.json()


def clics(link_id):
    redirect_clics.esperar_cola()
    db = SessionLocal()
    try:
        return db.query(models.Click).filter(models.Click.link_id == link_id).order_by(models.Click.id).all()
    finally:
        db.close()


def salida(id_en_canal):
    redirect_clics.esperar_cola()
    db = SessionLocal()
    try:
        return db.query(models.HubSalida).filter(models.HubSalida.id_en_canal == id_en_canal).all()
    finally:
        db.close()
