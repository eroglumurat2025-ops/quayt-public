"""
UBL-TR XML Generator — Faz 14a

Turkiye e-Fatura UBL 2.1 formatinda XML uretimi.
TR uyarlamasi: GIB tarafindan tanimli ozel namespace'ler ve alanlar.

Onemli notlar:
  - Mevzuat: e-Fatura Uygulamasi Versiyon 1.0+ (UBL-TR 1.2)
  - Schema: http://www.efatura.gov.tr/
  - UTF-8 + BOM olmadan
  - Profil: TICARIFATURA (B2B), TEMELFATURA (B2C/e-Arsiv)

Bu modul sadece XML icerigi uretir. Imzalama (XAdES) ve gonderim
provider responsibility'sidir.

Ornek kullanim:
    from app.services.efatura.ubl_xml import generate_ubl_xml
    xml = generate_ubl_xml(invoice, customer, items)
"""

from datetime import datetime
from decimal import Decimal
from typing import Optional
from xml.sax.saxutils import escape


# UBL-TR namespace'leri
NS_INVOICE = "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
NS_CAC = "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
NS_CBC = "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"
NS_EXT = "urn:oasis:names:specification:ubl:schema:xsd:CommonExtensionComponents-2"
NS_DS = "http://www.w3.org/2000/09/xmldsig#"


def _esc(value) -> str:
    """XML escape."""
    if value is None:
        return ""
    return escape(str(value))


def _fmt_decimal(value, places: int = 2) -> str:
    """2 ondalik decimal format (UBL std)."""
    if value is None:
        return "0.00"
    d = Decimal(str(value))
    fmt = f"{{:.{places}f}}"
    return fmt.format(d)


def _today_iso() -> str:
    """YYYY-MM-DD format."""
    return datetime.utcnow().strftime("%Y-%m-%d")


def _now_time() -> str:
    """HH:MM:SS+timezone format."""
    return datetime.utcnow().strftime("%H:%M:%S+00:00")


def generate_ubl_xml(
    invoice,
    items: list,
    customer,
    seller_unvan: str = "Quayt Limancilik AS",
    seller_vkn: str = "1234567890",
    seller_adres: str = "Liman Caddesi No:1 Tekirdag",
    seller_ticaret_sicil: Optional[str] = None,
    seller_mersis: Optional[str] = None,
    profile: str = "TICARIFATURA",  # veya TEMELFATURA (e-arsiv icin)
) -> str:
    """Invoice + items + customer'dan UBL-TR XML uret.

    Args:
        invoice: Invoice ORM objesi (musteri snapshot alanlari kullanilir)
        items: list[InvoiceItem]
        customer: Customer (yedek olarak; invoice.musteri_unvan vs onerli)
        seller_*: Quayt sirket bilgileri (default placeholder)
        profile: TICARIFATURA (e-fatura) veya TEMELFATURA (e-arsiv)

    Returns:
        UBL-TR XML string (UTF-8 declaration ile)
    """
    # Header bilgileri
    fatura_no = invoice.fatura_no
    fatura_tarihi = (invoice.tarih or datetime.utcnow()).strftime("%Y-%m-%d")
    fatura_saati = (invoice.tarih or datetime.utcnow()).strftime("%H:%M:%S")
    para_birimi = "TRY"

    # Alici bilgileri (snapshot Invoice'dan)
    alici_unvan = invoice.musteri_unvan or (customer.unvan if customer else "—")
    alici_vkn = invoice.musteri_vergi_no or (customer.vergi_no if customer else "0000000000")
    alici_vd = invoice.musteri_vergi_dairesi or (customer.vergi_dairesi if customer else "—")
    alici_adres = invoice.musteri_adres or (customer.adres if customer else "—")
    alici_tel = (customer.telefon if customer else "")
    alici_eposta = (customer.eposta if customer else "")

    # Tutarlar
    ara_toplam = invoice.ara_toplam_usd or 0  # Bu USD! TL'ye cevirelim
    kur = invoice.kur_usd_tl or 38.5
    ara_toplam_tl = round(ara_toplam * kur, 2)
    kdv_orani = invoice.kdv_pct or 20.0
    kdv_tl = round(ara_toplam_tl * (kdv_orani / 100), 2)
    genel_toplam_tl = round(ara_toplam_tl + kdv_tl, 2)

    # XML olustur — UBL-TR sira onemli
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<Invoice xmlns="' + NS_INVOICE + '"',
        '         xmlns:cac="' + NS_CAC + '"',
        '         xmlns:cbc="' + NS_CBC + '"',
        '         xmlns:ext="' + NS_EXT + '"',
        '         xmlns:ds="' + NS_DS + '">',
        # UBL Version
        '  <cbc:UBLVersionID>2.1</cbc:UBLVersionID>',
        # Customization (TR-specific)
        f'  <cbc:CustomizationID>TR1.2</cbc:CustomizationID>',
        # Profile (TICARIFATURA = e-Fatura, TEMELFATURA = e-Arsiv)
        f'  <cbc:ProfileID>{_esc(profile)}</cbc:ProfileID>',
        # Invoice no (Quayt fatura_no)
        f'  <cbc:ID>{_esc(fatura_no)}</cbc:ID>',
        # UUID — placeholder (provider GIB UUID atayacak)
        f'  <cbc:UUID>{_esc(fatura_no.replace("-", ""))}</cbc:UUID>',
        # Issue date / time
        f'  <cbc:IssueDate>{fatura_tarihi}</cbc:IssueDate>',
        f'  <cbc:IssueTime>{fatura_saati}</cbc:IssueTime>',
        # Invoice type code
        '  <cbc:InvoiceTypeCode>SATIS</cbc:InvoiceTypeCode>',
        # Currency
        f'  <cbc:DocumentCurrencyCode>{para_birimi}</cbc:DocumentCurrencyCode>',
        f'  <cbc:LineCountNumeric>{len(items)}</cbc:LineCountNumeric>',
        # ===== Seller (AccountingSupplierParty) =====
        '  <cac:AccountingSupplierParty>',
        '    <cac:Party>',
        f'      <cbc:WebsiteURI>https://tos.quayt.io</cbc:WebsiteURI>',
        '      <cac:PartyIdentification>',
        f'        <cbc:ID schemeID="VKN">{_esc(seller_vkn)}</cbc:ID>',
        '      </cac:PartyIdentification>',
        '      <cac:PartyName>',
        f'        <cbc:Name>{_esc(seller_unvan)}</cbc:Name>',
        '      </cac:PartyName>',
        '      <cac:PostalAddress>',
        f'        <cbc:StreetName>{_esc(seller_adres)}</cbc:StreetName>',
        '        <cbc:CitySubdivisionName>—</cbc:CitySubdivisionName>',
        '        <cbc:CityName>—</cbc:CityName>',
        '        <cac:Country><cbc:Name>Turkiye</cbc:Name></cac:Country>',
        '      </cac:PostalAddress>',
        '      <cac:PartyTaxScheme>',
        '        <cac:TaxScheme><cbc:Name>—</cbc:Name></cac:TaxScheme>',
        '      </cac:PartyTaxScheme>',
        '    </cac:Party>',
        '  </cac:AccountingSupplierParty>',
        # ===== Buyer (AccountingCustomerParty) =====
        '  <cac:AccountingCustomerParty>',
        '    <cac:Party>',
        '      <cac:PartyIdentification>',
        f'        <cbc:ID schemeID="{_esc("VKN" if len(alici_vkn) == 10 else "TCKN")}">{_esc(alici_vkn)}</cbc:ID>',
        '      </cac:PartyIdentification>',
        '      <cac:PartyName>',
        f'        <cbc:Name>{_esc(alici_unvan)}</cbc:Name>',
        '      </cac:PartyName>',
        '      <cac:PostalAddress>',
        f'        <cbc:StreetName>{_esc(alici_adres)}</cbc:StreetName>',
        '        <cbc:CitySubdivisionName>—</cbc:CitySubdivisionName>',
        '        <cbc:CityName>—</cbc:CityName>',
        '        <cac:Country><cbc:Name>Turkiye</cbc:Name></cac:Country>',
        '      </cac:PostalAddress>',
        '      <cac:PartyTaxScheme>',
        f'        <cac:TaxScheme><cbc:Name>{_esc(alici_vd)}</cbc:Name></cac:TaxScheme>',
        '      </cac:PartyTaxScheme>',
    ]

    if alici_tel or alici_eposta:
        parts.extend([
            '      <cac:Contact>',
            f'        <cbc:Telephone>{_esc(alici_tel)}</cbc:Telephone>' if alici_tel else '',
            f'        <cbc:ElectronicMail>{_esc(alici_eposta)}</cbc:ElectronicMail>' if alici_eposta else '',
            '      </cac:Contact>',
        ])

    parts.extend([
        '    </cac:Party>',
        '  </cac:AccountingCustomerParty>',
        # ===== Tax totals =====
        '  <cac:TaxTotal>',
        f'    <cbc:TaxAmount currencyID="{para_birimi}">{_fmt_decimal(kdv_tl)}</cbc:TaxAmount>',
        '    <cac:TaxSubtotal>',
        f'      <cbc:TaxableAmount currencyID="{para_birimi}">{_fmt_decimal(ara_toplam_tl)}</cbc:TaxableAmount>',
        f'      <cbc:TaxAmount currencyID="{para_birimi}">{_fmt_decimal(kdv_tl)}</cbc:TaxAmount>',
        f'      <cbc:Percent>{_fmt_decimal(kdv_orani, places=0)}</cbc:Percent>',
        '      <cac:TaxCategory>',
        '        <cac:TaxScheme><cbc:Name>KDV</cbc:Name><cbc:TaxTypeCode>0015</cbc:TaxTypeCode></cac:TaxScheme>',
        '      </cac:TaxCategory>',
        '    </cac:TaxSubtotal>',
        '  </cac:TaxTotal>',
        # ===== Legal monetary total =====
        '  <cac:LegalMonetaryTotal>',
        f'    <cbc:LineExtensionAmount currencyID="{para_birimi}">{_fmt_decimal(ara_toplam_tl)}</cbc:LineExtensionAmount>',
        f'    <cbc:TaxExclusiveAmount currencyID="{para_birimi}">{_fmt_decimal(ara_toplam_tl)}</cbc:TaxExclusiveAmount>',
        f'    <cbc:TaxInclusiveAmount currencyID="{para_birimi}">{_fmt_decimal(genel_toplam_tl)}</cbc:TaxInclusiveAmount>',
        f'    <cbc:PayableAmount currencyID="{para_birimi}">{_fmt_decimal(genel_toplam_tl)}</cbc:PayableAmount>',
        '  </cac:LegalMonetaryTotal>',
    ])

    # ===== Invoice Lines =====
    for idx, item in enumerate(items, start=1):
        miktar = float(item.miktar or 0)
        birim_fiyat_usd = float(item.birim_fiyat or 0)
        birim_fiyat_tl = round(birim_fiyat_usd * kur, 4)
        line_extension_tl = round(miktar * birim_fiyat_tl, 2)
        line_kdv_tl = round(line_extension_tl * (kdv_orani / 100), 2)
        line_total_tl = round(line_extension_tl + line_kdv_tl, 2)

        parts.extend([
            '  <cac:InvoiceLine>',
            f'    <cbc:ID>{idx}</cbc:ID>',
            f'    <cbc:InvoicedQuantity unitCode="{_esc(item.miktar_birim or "C62")}">{_fmt_decimal(miktar, 3)}</cbc:InvoicedQuantity>',
            f'    <cbc:LineExtensionAmount currencyID="{para_birimi}">{_fmt_decimal(line_extension_tl)}</cbc:LineExtensionAmount>',
            '    <cac:TaxTotal>',
            f'      <cbc:TaxAmount currencyID="{para_birimi}">{_fmt_decimal(line_kdv_tl)}</cbc:TaxAmount>',
            '      <cac:TaxSubtotal>',
            f'        <cbc:TaxableAmount currencyID="{para_birimi}">{_fmt_decimal(line_extension_tl)}</cbc:TaxableAmount>',
            f'        <cbc:TaxAmount currencyID="{para_birimi}">{_fmt_decimal(line_kdv_tl)}</cbc:TaxAmount>',
            f'        <cbc:Percent>{_fmt_decimal(kdv_orani, places=0)}</cbc:Percent>',
            '        <cac:TaxCategory><cac:TaxScheme><cbc:Name>KDV</cbc:Name><cbc:TaxTypeCode>0015</cbc:TaxTypeCode></cac:TaxScheme></cac:TaxCategory>',
            '      </cac:TaxSubtotal>',
            '    </cac:TaxTotal>',
            '    <cac:Item>',
            f'      <cbc:Name>{_esc(item.hizmet_adi or item.hizmet_kodu)}</cbc:Name>',
        ])
        if item.aciklama:
            parts.append(f'      <cbc:Description>{_esc(item.aciklama)}</cbc:Description>')
        parts.extend([
            '    </cac:Item>',
            '    <cac:Price>',
            f'      <cbc:PriceAmount currencyID="{para_birimi}">{_fmt_decimal(birim_fiyat_tl, 4)}</cbc:PriceAmount>',
            '    </cac:Price>',
            '  </cac:InvoiceLine>',
        ])

    parts.append('</Invoice>')
    return "\n".join(parts)
