import app.modules.pharmacy.models  # noqa: F401  (a sale's insurance membership: its foreign key needs the table registered)
from app.modules.sales.models.container import ContainerLedgerEntry
from app.modules.sales.models.customer import Customer
from app.modules.sales.models.deal import Deal
from app.modules.sales.models.delivery import Delivery, DeliveryLine
from app.modules.sales.models.order import Order
from app.modules.sales.models.order_item import OrderItem
from app.modules.sales.models.order_payment import OrderPayment
from app.modules.sales.models.quotation import Quotation, QuotationItem
from app.modules.sales.models.return_ import Return
from app.modules.sales.models.return_item import ReturnItem
from app.modules.sales.models.target import Target

__all__ = ["ContainerLedgerEntry", "Customer", "Deal", "Delivery", "DeliveryLine", "Order", "OrderItem", "OrderPayment", "Quotation", "QuotationItem", "Return", "ReturnItem", "Target"]
