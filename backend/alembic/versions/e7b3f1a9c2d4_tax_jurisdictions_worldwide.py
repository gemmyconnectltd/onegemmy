"""Tax templates for every country: each country as a jurisdiction (currency and tax authority) and its standard VAT/GST rate.

Revision ID: e7b3f1a9c2d4
Revises: d5a8c2e7f193

Every template is seeded pending_review: it calculates nothing until a qualified tax professional has checked it against
current law in Super Admin → Tax templates and approved it. Countries without a general VAT/GST (or where the tax is set by
states or provinces) get the jurisdiction only. Existing jurisdictions (Rwanda) are left as they are.
"""
import uuid

import sqlalchemy as sa

from alembic import op

revision = "e7b3f1a9c2d4"
down_revision = "d5a8c2e7f193"
branch_labels = None
depends_on = None

SOURCE = ("Pesaa starting point from published standard rates (2026). Not yet verified: confirm the rate, its start date and the "
          "authority against current law before approving.")
NOTES = "Seeded for every country. Review and approve before businesses can use it."

# (code, name, currency, tax authority, tax name, standard rate %); tax name None = no general VAT/GST seeded.
COUNTRIES = [
    # Africa
    ("DZ", "Algeria", "DZD", "Direction Générale des Impôts", "TVA", "19"),
    ("AO", "Angola", "AOA", "Administração Geral Tributária (AGT)", "IVA", "14"),
    ("BJ", "Benin", "XOF", "Direction Générale des Impôts", "TVA", "18"),
    ("BW", "Botswana", "BWP", "Botswana Unified Revenue Service (BURS)", "VAT", "14"),
    ("BF", "Burkina Faso", "XOF", "Direction Générale des Impôts", "TVA", "18"),
    ("BI", "Burundi", "BIF", "Office Burundais des Recettes (OBR)", "TVA", "18"),
    ("CV", "Cabo Verde", "CVE", "Direção Nacional de Receitas do Estado", "IVA", "15"),
    ("CM", "Cameroon", "XAF", "Direction Générale des Impôts", "TVA", "19.25"),
    ("CF", "Central African Republic", "XAF", "Direction Générale des Impôts et des Domaines", "TVA", "19"),
    ("TD", "Chad", "XAF", "Direction Générale des Impôts", "TVA", "18"),
    ("KM", "Comoros", "KMF", "Administration Générale des Impôts et des Domaines", None, None),
    ("CG", "Congo", "XAF", "Direction Générale des Impôts et des Domaines", "TVA", "18"),
    ("CD", "Congo (Democratic Republic)", "CDF", "Direction Générale des Impôts (DGI)", "TVA", "16"),
    ("CI", "Côte d'Ivoire", "XOF", "Direction Générale des Impôts", "TVA", "18"),
    ("DJ", "Djibouti", "DJF", "Direction des Impôts", "TVA", "10"),
    ("EG", "Egypt", "EGP", "Egyptian Tax Authority", "VAT", "14"),
    ("GQ", "Equatorial Guinea", "XAF", "Ministerio de Hacienda, Economía y Planificación", "IVA", "15"),
    ("ER", "Eritrea", "ERN", "Inland Revenue Department", None, None),
    ("SZ", "Eswatini", "SZL", "Eswatini Revenue Service", "VAT", "15"),
    ("ET", "Ethiopia", "ETB", "Ministry of Revenues", "VAT", "15"),
    ("GA", "Gabon", "XAF", "Direction Générale des Impôts", "TVA", "18"),
    ("GM", "Gambia", "GMD", "Gambia Revenue Authority", "VAT", "15"),
    ("GH", "Ghana", "GHS", "Ghana Revenue Authority", "VAT", "15"),
    ("GN", "Guinea", "GNF", "Direction Nationale des Impôts", "TVA", "18"),
    ("GW", "Guinea-Bissau", "XOF", "Direção Geral das Contribuições e Impostos", None, None),
    ("KE", "Kenya", "KES", "Kenya Revenue Authority", "VAT", "16"),
    ("LS", "Lesotho", "LSL", "Revenue Services Lesotho", "VAT", "15"),
    ("LR", "Liberia", "LRD", "Liberia Revenue Authority", None, None),
    ("LY", "Libya", "LYD", "Tax Authority", None, None),
    ("MG", "Madagascar", "MGA", "Direction Générale des Impôts", "TVA", "20"),
    ("MW", "Malawi", "MWK", "Malawi Revenue Authority", "VAT", "16.5"),
    ("ML", "Mali", "XOF", "Direction Générale des Impôts", "TVA", "18"),
    ("MR", "Mauritania", "MRU", "Direction Générale des Impôts", "TVA", "16"),
    ("MU", "Mauritius", "MUR", "Mauritius Revenue Authority", "VAT", "15"),
    ("MA", "Morocco", "MAD", "Direction Générale des Impôts", "TVA", "20"),
    ("MZ", "Mozambique", "MZN", "Autoridade Tributária de Moçambique", "IVA", "16"),
    ("NA", "Namibia", "NAD", "Namibia Revenue Agency (NamRA)", "VAT", "15"),
    ("NE", "Niger", "XOF", "Direction Générale des Impôts", "TVA", "19"),
    ("NG", "Nigeria", "NGN", "Nigeria Revenue Service", "VAT", "7.5"),
    ("ST", "São Tomé and Príncipe", "STN", "Direção dos Impostos", "IVA", "15"),
    ("SN", "Senegal", "XOF", "Direction Générale des Impôts et des Domaines", "TVA", "18"),
    ("SC", "Seychelles", "SCR", "Seychelles Revenue Commission", "VAT", "15"),
    ("SL", "Sierra Leone", "SLE", "National Revenue Authority", "GST", "15"),
    ("SO", "Somalia", "SOS", "Ministry of Finance", None, None),
    ("ZA", "South Africa", "ZAR", "South African Revenue Service (SARS)", "VAT", "15"),
    ("SS", "South Sudan", "SSP", "National Revenue Authority", None, None),
    ("SD", "Sudan", "SDG", "Taxation Chamber", "VAT", "17"),
    ("TZ", "Tanzania", "TZS", "Tanzania Revenue Authority", "VAT", "18"),
    ("TG", "Togo", "XOF", "Office Togolais des Recettes", "TVA", "18"),
    ("TN", "Tunisia", "TND", "Direction Générale des Impôts", "TVA", "19"),
    ("UG", "Uganda", "UGX", "Uganda Revenue Authority", "VAT", "18"),
    ("ZM", "Zambia", "ZMW", "Zambia Revenue Authority", "VAT", "16"),
    ("ZW", "Zimbabwe", "ZWG", "Zimbabwe Revenue Authority (ZIMRA)", "VAT", "15.5"),
    # Europe
    ("AL", "Albania", "ALL", "General Directorate of Taxation", "VAT", "20"),
    ("AD", "Andorra", "EUR", "Departament de Tributs i de Fronteres", "IGI", "4.5"),
    ("AT", "Austria", "EUR", "Federal Ministry of Finance", "VAT", "20"),
    ("BY", "Belarus", "BYN", "Ministry of Taxes and Duties", "VAT", "20"),
    ("BE", "Belgium", "EUR", "FPS Finance", "VAT", "21"),
    ("BA", "Bosnia and Herzegovina", "BAM", "Indirect Taxation Authority", "VAT", "17"),
    ("BG", "Bulgaria", "EUR", "National Revenue Agency", "VAT", "20"),
    ("HR", "Croatia", "EUR", "Tax Administration", "VAT", "25"),
    ("CY", "Cyprus", "EUR", "Tax Department", "VAT", "19"),
    ("CZ", "Czechia", "CZK", "Financial Administration", "VAT", "21"),
    ("DK", "Denmark", "DKK", "Danish Tax Agency (Skattestyrelsen)", "VAT", "25"),
    ("EE", "Estonia", "EUR", "Estonian Tax and Customs Board", "VAT", "24"),
    ("FI", "Finland", "EUR", "Finnish Tax Administration (Vero)", "VAT", "25.5"),
    ("FR", "France", "EUR", "Direction Générale des Finances Publiques (DGFiP)", "TVA", "20"),
    ("DE", "Germany", "EUR", "Federal Central Tax Office (BZSt) and state tax offices", "VAT", "19"),
    ("GR", "Greece", "EUR", "Independent Authority for Public Revenue (AADE)", "VAT", "24"),
    ("HU", "Hungary", "HUF", "National Tax and Customs Administration (NAV)", "VAT", "27"),
    ("IS", "Iceland", "ISK", "Iceland Revenue and Customs (Skatturinn)", "VAT", "24"),
    ("IE", "Ireland", "EUR", "Revenue Commissioners", "VAT", "23"),
    ("IT", "Italy", "EUR", "Agenzia delle Entrate", "IVA", "22"),
    ("XK", "Kosovo", "EUR", "Tax Administration of Kosovo", "VAT", "18"),
    ("LV", "Latvia", "EUR", "State Revenue Service", "VAT", "21"),
    ("LI", "Liechtenstein", "CHF", "Fiscal Authority", "VAT", "8.1"),
    ("LT", "Lithuania", "EUR", "State Tax Inspectorate", "VAT", "21"),
    ("LU", "Luxembourg", "EUR", "Administration de l'enregistrement, des domaines et de la TVA", "VAT", "17"),
    ("MT", "Malta", "EUR", "Commissioner for Revenue", "VAT", "18"),
    ("MD", "Moldova", "MDL", "State Tax Service", "VAT", "20"),
    ("MC", "Monaco", "EUR", "Direction des Services Fiscaux", "TVA", "20"),
    ("ME", "Montenegro", "EUR", "Revenue and Customs Administration", "VAT", "21"),
    ("NL", "Netherlands", "EUR", "Belastingdienst", "VAT", "21"),
    ("MK", "North Macedonia", "MKD", "Public Revenue Office", "VAT", "18"),
    ("NO", "Norway", "NOK", "Norwegian Tax Administration (Skatteetaten)", "VAT", "25"),
    ("PL", "Poland", "PLN", "National Revenue Administration (KAS)", "VAT", "23"),
    ("PT", "Portugal", "EUR", "Autoridade Tributária e Aduaneira", "IVA", "23"),
    ("RO", "Romania", "RON", "National Agency for Fiscal Administration (ANAF)", "VAT", "21"),
    ("RU", "Russia", "RUB", "Federal Tax Service", "VAT", "22"),
    ("SM", "San Marino", "EUR", "Tax Division", None, None),
    ("RS", "Serbia", "RSD", "Tax Administration", "VAT", "20"),
    ("SK", "Slovakia", "EUR", "Financial Administration", "VAT", "23"),
    ("SI", "Slovenia", "EUR", "Financial Administration (FURS)", "VAT", "22"),
    ("ES", "Spain", "EUR", "Agencia Tributaria (AEAT)", "IVA", "21"),
    ("SE", "Sweden", "SEK", "Swedish Tax Agency (Skatteverket)", "VAT", "25"),
    ("CH", "Switzerland", "CHF", "Federal Tax Administration (ESTV)", "VAT", "8.1"),
    ("UA", "Ukraine", "UAH", "State Tax Service", "VAT", "20"),
    ("GB", "United Kingdom", "GBP", "HM Revenue & Customs (HMRC)", "VAT", "20"),
    ("VA", "Vatican City", "EUR", None, None, None),
    # Central Asia and the Caucasus
    ("AM", "Armenia", "AMD", "State Revenue Committee", "VAT", "20"),
    ("AZ", "Azerbaijan", "AZN", "State Tax Service", "VAT", "18"),
    ("GE", "Georgia", "GEL", "Revenue Service", "VAT", "18"),
    ("KZ", "Kazakhstan", "KZT", "State Revenue Committee", "VAT", "16"),
    ("KG", "Kyrgyzstan", "KGS", "State Tax Service", "VAT", "12"),
    ("TJ", "Tajikistan", "TJS", "Tax Committee", "VAT", "14"),
    ("TM", "Turkmenistan", "TMT", "Main State Tax Service", "VAT", "15"),
    ("TR", "Türkiye", "TRY", "Revenue Administration (GİB)", "KDV", "20"),
    ("UZ", "Uzbekistan", "UZS", "Tax Committee", "VAT", "12"),
    # Middle East
    ("BH", "Bahrain", "BHD", "National Bureau for Revenue", "VAT", "10"),
    ("IR", "Iran", "IRR", "Iranian National Tax Administration", "VAT", "10"),
    ("IQ", "Iraq", "IQD", "General Commission for Taxes", None, None),
    ("IL", "Israel", "ILS", "Israel Tax Authority", "VAT", "18"),
    ("JO", "Jordan", "JOD", "Income and Sales Tax Department", "General sales tax", "16"),
    ("KW", "Kuwait", "KWD", "Ministry of Finance", None, None),
    ("LB", "Lebanon", "LBP", "Ministry of Finance", "VAT", "11"),
    ("OM", "Oman", "OMR", "Tax Authority", "VAT", "5"),
    ("PS", "Palestine", "ILS", "Ministry of Finance", "VAT", "16"),
    ("QA", "Qatar", "QAR", "General Tax Authority", None, None),
    ("SA", "Saudi Arabia", "SAR", "Zakat, Tax and Customs Authority (ZATCA)", "VAT", "15"),
    ("SY", "Syria", "SYP", "General Commission for Taxes and Fees", None, None),
    ("AE", "United Arab Emirates", "AED", "Federal Tax Authority", "VAT", "5"),
    ("YE", "Yemen", "YER", "Tax Authority", None, None),
    # Asia
    ("AF", "Afghanistan", "AFN", "Afghanistan Revenue Department", None, None),
    ("BD", "Bangladesh", "BDT", "National Board of Revenue", "VAT", "15"),
    ("BT", "Bhutan", "BTN", "Department of Revenue and Customs", None, None),
    ("BN", "Brunei", "BND", "Revenue Division, Ministry of Finance and Economy", None, None),
    ("KH", "Cambodia", "KHR", "General Department of Taxation", "VAT", "10"),
    ("CN", "China", "CNY", "State Taxation Administration", "VAT", "13"),
    ("HK", "Hong Kong", "HKD", "Inland Revenue Department", None, None),
    ("IN", "India", "INR", "Central Board of Indirect Taxes and Customs (GST)", "GST", "18"),
    ("ID", "Indonesia", "IDR", "Directorate General of Taxes", "VAT", "12"),
    ("JP", "Japan", "JPY", "National Tax Agency", "Consumption tax", "10"),
    ("KP", "North Korea", "KPW", None, None, None),
    ("KR", "South Korea", "KRW", "National Tax Service", "VAT", "10"),
    ("LA", "Laos", "LAK", "Tax Department", "VAT", "10"),
    ("MO", "Macao", "MOP", "Financial Services Bureau", None, None),
    ("MY", "Malaysia", "MYR", "Royal Malaysian Customs Department", "Sales tax", "10"),
    ("MV", "Maldives", "MVR", "Maldives Inland Revenue Authority", "GST", "8"),
    ("MN", "Mongolia", "MNT", "General Department of Taxation", "VAT", "10"),
    ("MM", "Myanmar", "MMK", "Internal Revenue Department", "Commercial tax", "5"),
    ("NP", "Nepal", "NPR", "Inland Revenue Department", "VAT", "13"),
    ("PK", "Pakistan", "PKR", "Federal Board of Revenue", "Sales tax", "18"),
    ("PH", "Philippines", "PHP", "Bureau of Internal Revenue", "VAT", "12"),
    ("SG", "Singapore", "SGD", "Inland Revenue Authority of Singapore (IRAS)", "GST", "9"),
    ("LK", "Sri Lanka", "LKR", "Inland Revenue Department", "VAT", "18"),
    ("TW", "Taiwan", "TWD", "Ministry of Finance", "Business tax (VAT)", "5"),
    ("TH", "Thailand", "THB", "Revenue Department", "VAT", "7"),
    ("TL", "Timor-Leste", "USD", "Tax Authority", None, None),
    ("VN", "Vietnam", "VND", "Tax Department, Ministry of Finance", "VAT", "10"),
    # Oceania
    ("AU", "Australia", "AUD", "Australian Taxation Office", "GST", "10"),
    ("FJ", "Fiji", "FJD", "Fiji Revenue and Customs Service", "VAT", "12.5"),
    ("KI", "Kiribati", "AUD", "Kiribati Revenue Services", "VAT", "12.5"),
    ("MH", "Marshall Islands", "USD", None, None, None),
    ("FM", "Micronesia", "USD", None, None, None),
    ("NR", "Nauru", "AUD", None, None, None),
    ("NZ", "New Zealand", "NZD", "Inland Revenue", "GST", "15"),
    ("PW", "Palau", "USD", "Bureau of Revenue and Taxation", "PGST", "10"),
    ("PG", "Papua New Guinea", "PGK", "Internal Revenue Commission", "GST", "10"),
    ("WS", "Samoa", "WST", "Ministry of Customs and Revenue", "VAGST", "15"),
    ("SB", "Solomon Islands", "SBD", "Inland Revenue Division", None, None),
    ("TO", "Tonga", "TOP", "Ministry of Revenue and Customs", "Consumption tax", "15"),
    ("TV", "Tuvalu", "AUD", None, None, None),
    ("VU", "Vanuatu", "VUV", "Customs and Inland Revenue", "VAT", "15"),
    # Americas
    ("AG", "Antigua and Barbuda", "XCD", "Inland Revenue Department", "ABST", "17"),
    ("AR", "Argentina", "ARS", "Agencia de Recaudación y Control Aduanero (ARCA)", "IVA", "21"),
    ("BS", "Bahamas", "BSD", "Department of Inland Revenue", "VAT", "10"),
    ("BB", "Barbados", "BBD", "Barbados Revenue Authority", "VAT", "17.5"),
    ("BZ", "Belize", "BZD", "Belize Tax Service", "GST", "12.5"),
    ("BO", "Bolivia", "BOB", "Servicio de Impuestos Nacionales", "IVA", "13"),
    ("BR", "Brazil", "BRL", "Receita Federal", None, None),
    ("CA", "Canada", "CAD", "Canada Revenue Agency", "GST", "5"),
    ("CL", "Chile", "CLP", "Servicio de Impuestos Internos", "IVA", "19"),
    ("CO", "Colombia", "COP", "DIAN", "IVA", "19"),
    ("CR", "Costa Rica", "CRC", "Ministerio de Hacienda", "IVA", "13"),
    ("CU", "Cuba", "CUP", "Oficina Nacional de Administración Tributaria (ONAT)", None, None),
    ("DM", "Dominica", "XCD", "Inland Revenue Division", "VAT", "15"),
    ("DO", "Dominican Republic", "DOP", "Dirección General de Impuestos Internos (DGII)", "ITBIS", "18"),
    ("EC", "Ecuador", "USD", "Servicio de Rentas Internas (SRI)", "IVA", "15"),
    ("SV", "El Salvador", "USD", "Ministerio de Hacienda", "IVA", "13"),
    ("GD", "Grenada", "XCD", "Inland Revenue Division", "VAT", "15"),
    ("GT", "Guatemala", "GTQ", "Superintendencia de Administración Tributaria (SAT)", "IVA", "12"),
    ("GY", "Guyana", "GYD", "Guyana Revenue Authority", "VAT", "14"),
    ("HT", "Haiti", "HTG", "Direction Générale des Impôts", "TCA", "10"),
    ("HN", "Honduras", "HNL", "Servicio de Administración de Rentas (SAR)", "ISV", "15"),
    ("JM", "Jamaica", "JMD", "Tax Administration Jamaica", "GCT", "15"),
    ("MX", "Mexico", "MXN", "Servicio de Administración Tributaria (SAT)", "IVA", "16"),
    ("NI", "Nicaragua", "NIO", "Dirección General de Ingresos", "IVA", "15"),
    ("PA", "Panama", "PAB", "Dirección General de Ingresos", "ITBMS", "7"),
    ("PY", "Paraguay", "PYG", "Dirección Nacional de Ingresos Tributarios (DNIT)", "IVA", "10"),
    ("PE", "Peru", "PEN", "SUNAT", "IGV", "18"),
    ("KN", "Saint Kitts and Nevis", "XCD", "Inland Revenue Department", "VAT", "17"),
    ("LC", "Saint Lucia", "XCD", "Inland Revenue Department", "VAT", "12.5"),
    ("VC", "Saint Vincent and the Grenadines", "XCD", "Inland Revenue Department", "VAT", "16"),
    ("SR", "Suriname", "SRD", "Belastingdienst Suriname", "VAT", "10"),
    ("TT", "Trinidad and Tobago", "TTD", "Board of Inland Revenue", "VAT", "12.5"),
    ("US", "United States", "USD", "Internal Revenue Service (federal); sales taxes are set by states", None, None),
    ("UY", "Uruguay", "UYU", "Dirección General Impositiva (DGI)", "IVA", "22"),
    ("VE", "Venezuela", "VES", "SENIAT", "IVA", "16"),
]

NO_VAT_NOTE = "No general VAT/GST seeded (none, or set by states/provinces). Add the taxes that apply after professional review."


def upgrade() -> None:
    conn = op.get_bind()
    existing = {c for (c,) in conn.execute(sa.text("SELECT code FROM tax_jurisdictions"))}
    for code, name, currency, authority, tax_name, rate in COUNTRIES:
        if code in existing:
            continue  # a jurisdiction Pesaa already keeps (Rwanda) is never changed here
        jid = uuid.uuid4()
        conn.execute(sa.text("INSERT INTO tax_jurisdictions (id, code, name, currency, authority, is_active, notes, created_at, updated_at) "
                             "VALUES (:id, :code, :name, :currency, :authority, true, :notes, now(), now())"),
                     {"id": jid, "code": code, "name": name, "currency": currency, "authority": authority,
                      "notes": "Rule templates are pending professional review." if tax_name else NO_VAT_NOTE})
        if tax_name and rate is not None:
            conn.execute(sa.text(
                "INSERT INTO tax_rule_templates (id, jurisdiction_id, tax_type, code, name, treatment, method, rate, recoverable, "
                "effective_from, status, source, notes, created_at, updated_at) VALUES (:id, :j, 'vat', 'VAT-S', :name, 'standard', "
                "'percentage', :rate, true, DATE '2000-01-01', 'pending_review', :source, :notes, now(), now())"),
                {"id": uuid.uuid4(), "j": jid, "name": f"{tax_name} standard rate", "rate": rate, "source": SOURCE, "notes": NOTES})


def downgrade() -> None:
    codes = [c[0] for c in COUNTRIES]
    # Only the jurisdictions this seed added and that no business uses (templates go with them: ON DELETE CASCADE).
    op.get_bind().execute(sa.text("DELETE FROM tax_jurisdictions WHERE code = ANY(:codes) AND code <> 'RW' "
                                  "AND code NOT IN (SELECT DISTINCT jurisdiction_code FROM tax_profiles)"), {"codes": codes})
