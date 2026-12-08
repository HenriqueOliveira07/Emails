"""
Extração heurística de dados de boletos e notas fiscais (NF-e) a partir de texto
de PDF/OCR ou do XML da NF-e. Sem dependências externas.
"""
import re
import xml.etree.ElementTree as ET
from typing import Any, Dict, Optional

# Linha digitável de boleto bancário (47 dígitos) e de convênio/arrecadação (48).
_BOLETO_RE = re.compile(
    r"\b(\d{5}[.\s]?\d{5}\s?\d{5}[.\s]?\d{6}\s?\d{5}[.\s]?\d{6}\s?\d\s?\d{14})\b"
)
_ARRECADACAO_RE = re.compile(r"\b(8\d{10}[-\s]?\d\s?(?:\d{11}[-\s]?\d\s?){3})\b")
# CNPJ formatado (00.000.000/0000-00) ou 14 dígitos logo após o rótulo "CNPJ".
_CNPJ_RE = re.compile(r"\b(\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2})\b|CNPJ\s*[:\-]?\s*(\d{14})\b", re.IGNORECASE)
_CHAVE_NFE_RE = re.compile(r"\b((?:\d{4}\s?){10}\d{4})\b")
_VALOR_RE = re.compile(
    r"(?:valor(?:\s+(?:total|do\s+documento|a\s+pagar|cobrado))?|total)\s*[:\-]?\s*R?\$?\s*"
    r"(\d{1,3}(?:\.\d{3})*,\d{2})",
    re.IGNORECASE,
)
_VENC_RE = re.compile(r"vencimento\s*[:\-]?\s*(\d{2}/\d{2}/\d{4})", re.IGNORECASE)

_NFE_NS = {"nfe": "http://www.portalfiscal.inf.br/nfe"}


def _digits(value: str) -> str:
    return re.sub(r"\D", "", value)


def _brl_to_float(value: str) -> Optional[float]:
    try:
        return float(value.replace(".", "").replace(",", "."))
    except ValueError:
        return None


def extract_from_text(text: str) -> Dict[str, Any]:
    """Extrai campos de boleto/NF a partir de texto livre. Retorna {} se nada for encontrado."""
    if not text:
        return {}
    data: Dict[str, Any] = {}

    m = _BOLETO_RE.search(text)
    if m and len(_digits(m.group(1))) == 47:
        data["tipo"] = "boleto"
        data["linha_digitavel"] = _digits(m.group(1))
    else:
        m = _ARRECADACAO_RE.search(text)
        if m and len(_digits(m.group(1))) == 48:
            data["tipo"] = "boleto_arrecadacao"
            data["linha_digitavel"] = _digits(m.group(1))

    for m in _CHAVE_NFE_RE.finditer(text):
        chave = _digits(m.group(1))
        if len(chave) == 44 and chave != data.get("linha_digitavel"):
            data.setdefault("tipo", "nota_fiscal")
            data["chave_nfe"] = chave
            break

    cnpjs = []
    for m in _CNPJ_RE.finditer(text):
        d = _digits(m.group(1) or m.group(2))
        if len(d) == 14 and d not in cnpjs:
            cnpjs.append(d)
    if cnpjs:
        data["cnpjs"] = cnpjs[:5]

    m = _VALOR_RE.search(text)
    if m:
        valor = _brl_to_float(m.group(1))
        if valor is not None:
            data["valor"] = valor

    m = _VENC_RE.search(text)
    if m:
        data["vencimento"] = m.group(1)

    # Só CNPJ isolado não caracteriza documento financeiro.
    if "tipo" not in data and "valor" not in data:
        return {}
    return data


def extract_from_nfe_xml(xml_bytes: bytes) -> Dict[str, Any]:
    """Extrai dados principais do XML de uma NF-e (layout SEFAZ). Retorna {} se não for NF-e."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return {}

    inf = root.find(".//nfe:infNFe", _NFE_NS)
    if inf is None:
        return {}

    def txt(path: str) -> Optional[str]:
        el = inf.find(path, _NFE_NS)
        return el.text.strip() if el is not None and el.text else None

    data: Dict[str, Any] = {"tipo": "nfe_xml"}
    chave = _digits(inf.get("Id", ""))
    if len(chave) == 44:
        data["chave_nfe"] = chave
    for key, path in {
        "numero": "nfe:ide/nfe:nNF",
        "emissao": "nfe:ide/nfe:dhEmi",
        "emitente": "nfe:emit/nfe:xNome",
        "emitente_cnpj": "nfe:emit/nfe:CNPJ",
        "destinatario": "nfe:dest/nfe:xNome",
    }.items():
        value = txt(path)
        if value:
            data[key] = value
    total = txt("nfe:total/nfe:ICMSTot/nfe:vNF")
    if total:
        try:
            data["valor"] = float(total)
        except ValueError:
            pass
    return data
