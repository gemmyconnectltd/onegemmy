"""Today's built-in system pages (Company, Impact, Careers, Contact, Security, Pricing, Solutions, Products, Industries, Resources) as
CMS sections, so editors start from the live content instead of an empty page. Kept word for word with the website's built-in pages."""

REGISTER = {"label": "Get started", "href": "app:/register"}
JOIN = {"label": "Introduce yourself", "href": "mailto:info@pesaa.io?subject=Interested%20in%20joining%20Pesaa", "icon": "Mail"}


def _hero(eyebrow: str, heading: str, description: str, image: str | None = None, alt: str = "", **extra) -> tuple:
    return ("Hero", "hero", {"eyebrow": eyebrow, "heading": heading, "description": description,
                             "image": {"src": image, "alt": alt} if image else None, **extra})


def _cards(name: str, items: list[tuple[str, str, str]], *, eyebrow: str = "", heading: str = "", anchor: str = "") -> tuple:
    return (name, "feature_grid", {"eyebrow": eyebrow, "heading": heading, "anchor": anchor,
                                   "items": [{"title": t, "description": d, "icon": i} for i, t, d in items]})


def _text(name: str, paragraphs: list[str], *, heading: str = "", anchor: str = "") -> tuple:
    return (name, "rich_text", {"heading": heading, "anchor": anchor, "body": [{"type": "paragraph", "text": p} for p in paragraphs]})


def _cta(heading: str, description: str = "") -> tuple:
    return ("Call to action", "cta", {"heading": heading, "description": description, "primary_cta": REGISTER, "background": "brand"})


SOLUTION_MODULES = [
    ("pos", "Point of Sale", "A Point-of-Sale System Built for Fast Checkout",
     "Search or scan a product, ring it up, and take cash, mobile money, or card — fast enough for a real line at the register, on any browser you already have. Every sale updates stock and the books at the same time, automatically.",
     ["No special terminal hardware needed", "Cash, Mobile Money, and Card", "Hold a sale and come back to it later", "Works on the same account as the web dashboard"],
     "/screenshots/pos-current.webp", "Pesaa point of sale screen with products in the cart, totals, and a payment method selector"),
    ("inventory", "Inventory", "Know exactly what's in stock, everywhere",
     "Track stock across every warehouse in real time, with low-stock alerts and purchase orders that keep you ahead of demand instead of reacting to it. Every receipt, sale, and return moves the same number.",
     ["Multi-warehouse tracking", "Low-stock alerts", "Purchase orders, transfers & returns", "Batch, serial, and variant support"],
     "/screenshots/inventory-current.webp", "Pesaa inventory overview for an electronics shop, showing stock health and top products by value"),
    ("accounting", "Accounting", "Your books, always up to date",
     "Invoicing, expenses, and financial reports stay in sync with every sale and purchase automatically — no manual reconciliation, no surprises at month end.",
     ["Automated invoicing", "Expense tracking", "Real-time profit & loss", "Chart of accounts & journal entries"],
     "/screenshots/accounting-current.webp", "Pesaa accounting overview showing income vs expenses and recent activity"),
    ("sales", "Sales & CRM", "Close deals faster, never lose track of a lead",
     "A visual pipeline from first contact to closed deal, with quotes, commissions, and targets built in — so your whole sales team works from one source of truth.",
     ["Drag-and-drop pipeline", "Quotes & commissions", "Team targets & performance", "Customer history in one place"],
     "/screenshots/crm-current.webp", "Pesaa CRM pipeline showing leads, qualified deals, and closed-won value by stage"),
    ("hr", "HR & Payroll", "Your team, without a separate HR tool",
     "Attendance, leave, and payroll for your team, tracked alongside the rest of the business instead of in a tool nobody logs into.",
     ["Employee directory", "Attendance & leave", "Payroll", "Performance reviews"],
     "/screenshots/hr-current.webp", "Pesaa employee directory with team totals, departments and employment status; personal fields redacted"),
    ("procurement", "Purchases", "Suppliers, purchase orders, and bills in one flow",
     "Raise a purchase order, receive the goods, and the bill it creates is tracked through to payment — so you always know what you owe and to whom.",
     ["Supplier directory", "Purchase orders & requisitions", "Goods receiving", "Supplier bills & payments"],
     "/screenshots/purchases-current.webp", "Pesaa purchases overview with orders, suppliers and spending"),
    ("manufacturing", "Manufacturing", "Plan production, track it through the floor",
     "Bills of materials, work orders, and output tracking for businesses that make what they sell, not just resell it.",
     ["Bills of materials", "Work orders", "Materials tracking", "Production analytics"],
     "/screenshots/manufacturing-current.webp", "Pesaa manufacturing overview with production workflows"),
]

PRICING_FAQ = [
    ("Is a credit card required to get started?", "No. You can register and explore without a card — choose a plan when your business is ready."),
    ("Can I change plans later?", "Yes, at any time. Moving between plans does not affect your data — sales, inventory, and accounting records carry over as-is."),
    ("Is there an implementation or setup fee?", "No setup fees on any plan. Your account is operational within minutes of registration."),
    ("Which currencies are supported?", "Pesaa supports RWF, KES, UGX, TZS, and USD natively — pricing and reporting run in whichever currency your business operates in."),
    ("How is Enterprise pricing determined?", "Enterprise pricing is quote-based, scoped to branch count, integration requirements, and support needs — contact our team for a tailored proposal."),
]

SYSTEM_SECTIONS: dict[str, list[tuple[str, str, dict]]] = {
    "/impact": [
        _hero("Built for growing businesses", "Small and Mid-Sized Businesses Drive the East African Economy",
              "Pesaa is an early-stage company — we don't report figures or partnerships we haven't earned yet. Here's what we're prepared to commit to today.",
              "/marketing/wholesale-owner.webp", "Illustrative wholesale merchant managing his business"),
        ("By the numbers", "stats", {"heading": "By the numbers", "items": [
            {"value": "", "label": "Businesses already using Pesaa", "source": "live:businesses"},
            {"value": "", "label": "Modules in one platform", "source": "live:modules"},
            {"value": "", "label": "Currencies supported", "source": "live:currencies"},
            {"value": "100%", "label": "Of every business's data kept isolated to their own account"}]}),
        ("Trust badges", "component", {"name": "trust_badges"}),
        _cards("What we commit to", [
            ("Coins", "Accessible pricing for every business size", "Plans are priced so a single-location owner can access real point-of-sale and inventory tools — not only businesses that can already afford a dedicated accountant."),
            ("Languages", "Localized for the languages businesses actually operate in", "English, Kinyarwanda, and Swahili, with RWF, KES, UGX, TZS, and USD supported natively — not translated as an afterthought."),
            ("Smartphone", "Mobile-first, for the device your team already carries", "A dedicated mobile app handles checkout, inventory, and daily sales, synced with the web dashboard in real time — no additional hardware required."),
            ("ShieldCheck", "Your data remains your own", "Every business's data is isolated to its own account, with export available at any time — no vendor lock-in.")]),
        _text("Where we stand today", [
            "We are a small, early-stage company. We do not yet have the formal partnerships, certifications, or track record we'd want to quantify — and we'd rather state that directly than include claims we can't substantiate.",
            "What we can demonstrate is the product itself, and the businesses running on it. As that track record grows, this page will reflect it."],
            heading="Where we stand today"),
        _cta("Become One of Our Early Customer Stories", "Get started at no cost, and if the platform delivers for your business, we'd be glad to feature your story here."),
    ],
    "/company": [
        _hero("About Pesaa", "Business Management Software Built for Operational Excellence", "Pesaa is headquartered in Kigali, Rwanda.",
              "/marketing/business-owner-banner.webp", "Illustrative business owner in a neighbourhood shop"),
        _text("About us", [
            "Pesaa was founded on a clear observation: small and mid-sized businesses across East Africa were operating on a patchwork of spreadsheets, manual records, and disconnected software — separate systems for sales, inventory, and accounting that rarely stayed in sync.",
            "Our team, based in Kigali, built Pesaa to be the single platform a business owner relies on daily — for point of sale, inventory, accounting, and workforce management — replacing a stack of five disconnected tools with one."],
            heading="Built to Solve a Real Operational Problem", anchor="about"),
        _text("Our mission", [
            "Implementing reliable business software shouldn't require an IT department. Our mission is to deliver accurate sales, inventory, and accounting tools that are simple enough for a single owner-operator, and robust enough for a growing, multi-branch team."],
            heading="Enterprise-Grade Tools, Accessible to Every Business", anchor="mission"),
        _cards("Our values", [
            ("Target", "Built around real operational needs", "Every feature ships to solve a workflow problem a real shop, warehouse, or back office actually has — not to demonstrate technical capability."),
            ("ShieldCheck", "Data integrity by design", "Stock counts, sales totals, and financial reports stay consistent with each other by construction, not through manual reconciliation."),
            ("Globe2", "Localized for East African markets", "RWF, KES, UGX, TZS, and USD, in English, Kinyarwanda, or Swahili — built for the region from day one, not translated as an afterthought."),
            ("Heart", "Pricing that scales with you", "A single-location business and a multi-branch operation have different needs — our plans scale with the business, not against it.")],
            eyebrow="Our values", heading="Our operating principles", anchor="values"),
        ("Our team", "cta", {"anchor": "careers", "heading": "A lean team, by design", "background": "light", "primary_cta": JOIN,
                             "description": "We operate with a deliberately small team, which means everyone who works on Pesaa engages directly with the businesses that use it. We don't have open positions listed at the moment, but we welcome inquiries from people interested in joining us."}),
    ],
    "/careers": [
        _hero("Build with us", "Careers at Pesaa",
              "We're a lean team building enterprise-grade business management software for companies across East Africa. We don't have open positions listed at the moment, but we welcome inquiries from people interested in joining us.",
              primary_cta=JOIN),
    ],
    "/contact": [
        _hero("Let’s talk", "Contact our team",
              "Have questions about Pesaa, need help selecting a plan, or want to discuss your business’s requirements? We’re here to help."),
        ("Contact", "contact", {"details": [
            {"label": "Email us", "value": "info@pesaa.io", "href": "mailto:info@pesaa.io"},
            {"label": "Headquarters", "value": "Rwanda, serving businesses across East Africa."}],
            "description": "For sales inquiries, support, or general questions."}),
    ],
    "/security": [
        _hero("Trust & transparency", "Security", "We know you're trusting Pesaa with real business data — sales, customers, inventory, and finances. Here's a plain look at how we protect it."),
        _cards("How we protect your data", [
            ("KeyRound", "Password security", "Passwords are never stored in plain text. They're hashed with bcrypt before being saved, so even we can't read them."),
            ("ShieldCheck", "Token-based authentication", "Access to your account is controlled with short-lived authentication tokens, so a leaked token doesn't grant indefinite access."),
            ("Building2", "Tenant data isolation", "Every business's data is scoped to that business at the data layer. Our engineering rules treat any cross-tenant data access as a bug to be prevented, not a feature."),
            ("Lock", "Encrypted in transit", "Pesaa is served over HTTPS, so data moving between your browser and our servers is encrypted.")]),
        ("Infrastructure and approach", "rich_text", {"body": [
            {"type": "heading", "text": "Infrastructure"},
            {"type": "paragraph", "text": "Pesaa runs on managed cloud infrastructure rather than self-hosted servers, so the underlying hardware, network, and database are operated by established infrastructure providers."},
            {"type": "heading", "text": "Our approach"},
            {"type": "paragraph", "text": "We're a growing team building Pesaa for businesses across East Africa, and security is something we invest in continuously rather than treat as a one-time checklist. If you have specific security or compliance requirements for your business, reach out — we're happy to talk through what we support today and what's on our roadmap."},
            {"type": "heading", "text": "Report a concern"},
            {"type": "paragraph", "text": "If you believe you've found a security issue, please email us at [info@pesaa.io](mailto:info@pesaa.io) with details. We take reports seriously and will follow up directly."}]}),
    ],
    "/pricing": [
        _hero("Plans & pricing", "Plans That Scale With Your Business",
              "From a single-location owner-operator to a multi-branch enterprise, Pesaa scales with your operations. Pick the plan that fits today and upgrade as your needs grow."),
        ("Plans", "pricing_intro", {"notes": ["Not sure which plan fits? Contact us and we'll help you choose. Annual billing saves 20%."]}),
        ("Compare every feature", "component", {"name": "plan_comparison", "heading": "Compare every feature", "description": "See exactly what is included in each plan."}),
        ("Frequently asked questions", "faq", {"heading": "Frequently Asked Questions",
                                               "items": [{"question": q, "answer": [{"type": "paragraph", "text": a}]} for q, a in PRICING_FAQ]}),
        _cta("Consolidate Your Business Operations Today", "No credit card required, and you may cancel at any time."),
    ],
    "/solutions": [
        _hero("One connected platform", "Every Business Function, One Integrated Platform",
              "Activate the modules your business needs today. Add more as you scale — same account, same data, no migration required.",
              "/marketing/shop-owner.webp", "Illustrative shop owner managing her business on a tablet"),
        *[(eyebrow, "media_split", {"anchor": anchor, "eyebrow": eyebrow, "heading": heading, "description": text, "variant": "device",
                                     "image_side": "left" if i % 2 else "right", "image": {"src": shot, "alt": alt},
                                     "bullets": [{"title": p} for p in points]})
          for i, (anchor, eyebrow, heading, text, points, shot, alt) in enumerate(SOLUTION_MODULES)],
        _cta("See the Platform Running With Your Own Data"),
    ],
    "/products": [
        _hero("The Pesaa platform", "A connected toolkit for your business.", "Explore each product, understand the workflow, and build the workspace your team needs."),
        ("All products", "component", {"name": "product_directory"}),
        _cta("Ready to simplify how your business runs?"),
    ],
    "/industries": [
        _hero("Industry solutions", "Business tools that fit the way you work.", "Explore workflows for your industry, then choose the modules that fit your operations."),
        ("All industries", "component", {"name": "industry_directory"}),
        _cta("Ready to simplify how your business runs?"),
    ],
    "/resources": [
        _hero("Resources for your business", "Insights on Sales, Inventory, and Financial Operations",
              "Practical guidance for business owners, drawn directly from building this platform.", "/marketing/cafe-owner.webp", "Illustrative café owner at work"),
    ],
}
