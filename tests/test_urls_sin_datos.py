"""T109 · FR-021: las direcciones solo llevan códigos opacos; el código de contacto no viaja al destino."""

from tests.util_us4 import cliente, nuevo_enlace


def test_el_destino_no_recibe_el_codigo_de_contacto():
    c = cliente()
    link = nuevo_enlace(c)
    r = c.get(f"/{link['slug']}?c=tok_Abc12345", follow_redirects=False)
    assert r.headers["location"] == link["target_url"]


def test_solo_se_acepta_un_codigo_opaco():
    from app.redirect_clics import token_valido

    assert token_valido("tok_Abc12345") and token_valido("a" * 64)
    for malo in ("ana@ejemplo.com", "+584120000000", "corto", "a" * 65, "con espacio aaaa", None, ""):
        assert not token_valido(malo)
