import asyncio
import base64
from datetime import datetime, timezone

import pytest

from app.services.attachment_handler import AttachmentHandler
from app.utils.invoice_extractor import extract_from_nfe_xml, extract_from_text


def _att(name, content: bytes):
    return {"name": name, "contentType": "", "contentBytes": base64.b64encode(content).decode()}


@pytest.fixture
def handler(tmp_path):
    return AttachmentHandler(base_path=str(tmp_path))


EMAIL = {
    "received_at": datetime(2026, 5, 26, 8, 42, tzinfo=timezone.utc),
    "sender_email": "contas@fornecedorx.com",
    "sender_name": "Fornecedor X",
}


@pytest.mark.parametrize(
    "name,ok",
    [
        ("nota.pdf", True),
        ("planilha.XLSX", True),
        ("dados.csv", True),
        ("nfe.xml", True),
        ("fatura.pdf.exe", False),
        ("fatura.exe.pdf", False),
        ("macro.docm", False),
        ("pagina.html", False),
        ("semextensao", False),
    ],
)
def test_extension_policy(name, ok):
    assert AttachmentHandler._is_extension_allowed(name)[0] is ok


def test_saves_in_date_sender_tree_and_dedupes(handler, tmp_path):
    pdf = b"%PDF-1.4 conteudo"
    saved = asyncio.run(handler.save_attachments(EMAIL, [_att("nota.pdf", pdf), _att("nota.pdf", pdf)]))
    assert len(saved) == 2
    expected_dir = tmp_path / "2026" / "05" / "26" / "Fornecedor X"
    assert {p.name for p in expected_dir.iterdir()} == {s["filename"] for s in saved}
    assert saved[0]["filename"] != saved[1]["filename"]


def test_blocks_disguised_executable(handler):
    saved = asyncio.run(
        handler.save_attachments(EMAIL, [_att("boleto.pdf", b"MZ\x90\x00fake"), _att("x.csv", b"MZ..")])
    )
    assert saved == []


def test_extract_boleto_from_text():
    text = (
        "Banco XPTO  Vencimento: 30/05/2026\n"
        "23790.12345 60000.123456 78901.234567 1 98760000150000\n"
        "Beneficiário CNPJ 12.345.678/0001-90  Valor do documento R$ 1.500,00"
    )
    data = extract_from_text(text)
    assert data["tipo"] == "boleto"
    assert len(data["linha_digitavel"]) == 47
    assert data["vencimento"] == "30/05/2026"
    assert data["valor"] == 1500.0
    assert data["cnpjs"] == ["12345678000190"]


def test_extract_text_without_financial_data():
    assert extract_from_text("Reunião amanhã às 10h, CNPJ 12.345.678/0001-90") == {}


def test_extract_nfe_xml():
    xml = b"""<?xml version="1.0"?>
<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe"><NFe><infNFe Id="NFe35260512345678000190550010000012341000012345">
<ide><nNF>1234</nNF><dhEmi>2026-05-26T08:00:00-03:00</dhEmi></ide>
<emit><CNPJ>12345678000190</CNPJ><xNome>Fornecedor X LTDA</xNome></emit>
<dest><xNome>Empresa Cliente</xNome></dest>
<total><ICMSTot><vNF>2500.75</vNF></ICMSTot></total>
</infNFe></NFe></nfeProc>"""
    data = extract_from_nfe_xml(xml)
    assert data["tipo"] == "nfe_xml"
    assert data["numero"] == "1234"
    assert data["emitente"] == "Fornecedor X LTDA"
    assert data["valor"] == 2500.75
    assert len(data["chave_nfe"]) == 44
    assert extract_from_nfe_xml(b"<nao-e-nfe/>") == {}
