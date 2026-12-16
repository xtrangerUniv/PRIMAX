from dataclasses import dataclass, field


@dataclass
class AccountConfig:
    plate: str
    alias: str = ""
    monthly_quota: float = 0.0
    is_owner: bool = False

    @property
    def display_name(self) -> str:
        clean = self.alias.strip()
        return clean if clean else self.plate


@dataclass
class ConsumptionTx:
    tx_id: str
    plate: str
    month_key: str
    date_str: str
    amount: float
    site: str = ""
    fuel: str = ""


@dataclass
class ThirdPartyPayment:
    pay_id: str
    plate: str
    date_str: str
    amount: float
    reference: str = ""


@dataclass
class CardDeposit:
    deposit_id: str
    date_str: str
    month_key: str
    amount: float
    receipt_rel_path: str = ""
    note: str = ""


@dataclass
class FlotaState:
    accounts: dict[str, AccountConfig] = field(default_factory=dict)
    consumptions: list[ConsumptionTx] = field(default_factory=list)
    payments: list[ThirdPartyPayment] = field(default_factory=list)
    deposits: list[CardDeposit] = field(default_factory=list)


def identidad_pago(payment: ThirdPartyPayment) -> tuple[str, str, float, str]:
    plate = "".join(
        character
        for character in payment.plate.strip().upper()
        if character.isalnum()
    )
    reference = " ".join(payment.reference.casefold().split())
    return plate, payment.date_str.strip(), round(payment.amount, 2), reference


def deduplicar_pagos(
    payments: list[ThirdPartyPayment],
) -> list[ThirdPartyPayment]:
    unique_payments = []
    seen = set()
    for payment in payments:
        identity = identidad_pago(payment)
        if identity not in seen:
            seen.add(identity)
            unique_payments.append(payment)
    return unique_payments