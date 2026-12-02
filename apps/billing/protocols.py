from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.billing.models import PaymentTransaction
from apps.billing.providers import valid_click_signature
from apps.billing.services import BillingError, cancel_payment, invoice_balance, settle_payment

PAYME_ERRORS = {
    "INVALID_JSON": (-32700, "Parse error"),
    "INVALID_REQUEST": (-32600, "Invalid request"),
    "METHOD_NOT_FOUND": (-32601, "Method not found"),
    "INVALID_PARAMS": (-32602, "Invalid params"),
    "AUTH": (-32504, "Insufficient privilege to perform this method"),
    "SYSTEM": (-32400, "System error"),
    "AMOUNT": (-31001, "Incorrect amount"),
    "TRANSACTION": (-31003, "Transaction not found"),
    "OPERATION": (-31008, "Cannot perform this operation"),
}


def _timestamp_ms(value):
    return int(value.timestamp() * 1000)


def _payme_error(request_id, error_name, data=None):
    code, message = PAYME_ERRORS[error_name]
    error = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return {"jsonrpc": "2.0", "id": request_id, "error": error}


def _payme_result(request_id, result):
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _payme_payment(account):
    payment_id = account.get("payment_id") if isinstance(account, dict) else None
    if payment_id is None:
        raise BillingError("Invalid payment account.")
    try:
        return (
            PaymentTransaction.objects.select_for_update()
            .select_related("invoice")
            .get(
                public_id=str(payment_id),
                provider=PaymentTransaction.Provider.PAYME,
            )
        )
    except (ValueError, TypeError, ValidationError, PaymentTransaction.DoesNotExist) as error:
        raise BillingError("Invalid payment account.") from error


def _payme_validate_amount(payment, amount):
    if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
        return False
    return Decimal(amount) == payment.amount * 100


def _payme_state(payment):
    if payment.status == PaymentTransaction.Status.SUCCEEDED:
        return 2
    if payment.status == PaymentTransaction.Status.REFUNDED:
        return -2
    if payment.status in {
        PaymentTransaction.Status.CANCELLED,
        PaymentTransaction.Status.FAILED,
    }:
        return -1
    return 1


def _payme_transaction(payment):
    return str(payment.pk)


def _payme_timestamp(value):
    return value or 0


def _expire_unprepared_payment(payment):
    if payment.status == PaymentTransaction.Status.INITIATED and (
        payment.expires_at is None or payment.expires_at <= timezone.now()
    ):
        payment.status = PaymentTransaction.Status.CANCELLED
        payment.save(update_fields=("status", "updated_at"))
        return True
    return False


@transaction.atomic
def process_payme_request(payload):
    request_id = payload.get("id")
    method = payload.get("method")
    params = payload.get("params")
    if not isinstance(method, str) or not isinstance(params, dict):
        return _payme_error(request_id, "INVALID_REQUEST")

    if method in {"CheckPerformTransaction", "CreateTransaction"}:
        try:
            payment = _payme_payment(params.get("account"))
        except BillingError:
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {
                    "code": -31050,
                    "message": "Payment account was not found",
                    "data": {"payment_id": "Invalid payment reference"},
                },
            }
        amount = params.get("amount")
        if not _payme_validate_amount(payment, amount):
            return _payme_error(request_id, "AMOUNT")

        if method == "CheckPerformTransaction":
            if _expire_unprepared_payment(payment):
                return _payme_error(request_id, "OPERATION")
            if invoice_balance(payment.invoice) < payment.amount:
                return _payme_error(request_id, "OPERATION")
            if payment.status not in {
                PaymentTransaction.Status.INITIATED,
                PaymentTransaction.Status.PROCESSING,
            }:
                return _payme_error(request_id, "OPERATION")
            return _payme_result(request_id, {"allow": True})

        provider_id = params.get("id")
        created_at = params.get("time")
        if not isinstance(provider_id, str) or not provider_id:
            return _payme_error(request_id, "INVALID_PARAMS")
        if isinstance(created_at, bool) or not isinstance(created_at, int):
            return _payme_error(request_id, "INVALID_PARAMS")
        if _expire_unprepared_payment(payment):
            return _payme_error(request_id, "OPERATION")
        if payment.provider_transaction_id:
            if payment.provider_transaction_id != provider_id:
                return _payme_error(request_id, "OPERATION")
        elif (
            payment.status != PaymentTransaction.Status.INITIATED
            or invoice_balance(payment.invoice) < payment.amount
            or PaymentTransaction.objects.filter(
                provider=PaymentTransaction.Provider.PAYME,
                provider_transaction_id=provider_id,
            )
            .exclude(pk=payment.pk)
            .exists()
        ):
            return _payme_error(request_id, "OPERATION")
        else:
            payment.provider_transaction_id = provider_id
            payment.provider_created_at = created_at
            payment.status = PaymentTransaction.Status.PROCESSING
            payment.expires_at = timezone.now() + timedelta(hours=12)
            try:
                with transaction.atomic():
                    payment.save(
                        update_fields=(
                            "provider_transaction_id",
                            "provider_created_at",
                            "status",
                            "expires_at",
                            "updated_at",
                        )
                    )
            except IntegrityError:
                return _payme_error(request_id, "OPERATION")
        return _payme_result(
            request_id,
            {
                "create_time": _timestamp_ms(payment.created_at),
                "transaction": _payme_transaction(payment),
                "state": _payme_state(payment),
            },
        )

    if method in {"PerformTransaction", "CancelTransaction", "CheckTransaction"}:
        provider_id = params.get("id")
        if not isinstance(provider_id, str) or not provider_id:
            return _payme_error(request_id, "INVALID_PARAMS")
        try:
            payment = (
                PaymentTransaction.objects.select_for_update()
                .select_related("invoice")
                .get(
                    provider=PaymentTransaction.Provider.PAYME,
                    provider_transaction_id=provider_id,
                )
            )
        except PaymentTransaction.DoesNotExist:
            return _payme_error(request_id, "TRANSACTION")

        if method == "PerformTransaction":
            if payment.status == PaymentTransaction.Status.SUCCEEDED:
                return _payme_result(
                    request_id,
                    {
                        "transaction": _payme_transaction(payment),
                        "perform_time": _payme_timestamp(payment.provider_performed_at),
                        "state": 2,
                    },
                )
            if payment.status != PaymentTransaction.Status.PROCESSING:
                return _payme_error(request_id, "OPERATION")
            performed_at = _timestamp_ms(timezone.now())
            try:
                settle_payment(payment.pk, provider_id, performed_at)
            except BillingError:
                return _payme_error(request_id, "OPERATION")
            return _payme_result(
                request_id,
                {
                    "transaction": _payme_transaction(payment),
                    "perform_time": performed_at,
                    "state": 2,
                },
            )

        if method == "CancelTransaction":
            reason = params.get("reason")
            if reason is not None and (isinstance(reason, bool) or not isinstance(reason, int)):
                return _payme_error(request_id, "INVALID_PARAMS")
            refunded = payment.status == PaymentTransaction.Status.SUCCEEDED
            if payment.status not in {
                PaymentTransaction.Status.INITIATED,
                PaymentTransaction.Status.PROCESSING,
                PaymentTransaction.Status.SUCCEEDED,
                PaymentTransaction.Status.CANCELLED,
                PaymentTransaction.Status.REFUNDED,
            }:
                return _payme_error(request_id, "OPERATION")
            cancelled_at = payment.provider_cancelled_at or _timestamp_ms(timezone.now())
            try:
                cancel_payment(
                    payment.pk,
                    reason=reason,
                    cancelled_at=cancelled_at,
                    refunded=refunded,
                )
            except BillingError:
                return _payme_error(request_id, "OPERATION")
            payment.refresh_from_db()
            return _payme_result(
                request_id,
                {
                    "transaction": _payme_transaction(payment),
                    "cancel_time": _payme_timestamp(payment.provider_cancelled_at),
                    "state": _payme_state(payment),
                },
            )

        return _payme_result(
            request_id,
            {
                "create_time": _timestamp_ms(payment.created_at),
                "perform_time": _payme_timestamp(payment.provider_performed_at),
                "cancel_time": _payme_timestamp(payment.provider_cancelled_at),
                "transaction": _payme_transaction(payment),
                "state": _payme_state(payment),
                "reason": payment.provider_cancel_reason,
            },
        )

    if method == "GetStatement":
        from_time = params.get("from")
        to_time = params.get("to")
        if (
            isinstance(from_time, bool)
            or isinstance(to_time, bool)
            or not isinstance(from_time, int)
            or not isinstance(to_time, int)
            or from_time > to_time
        ):
            return _payme_error(request_id, "INVALID_PARAMS")
        payments = PaymentTransaction.objects.filter(
            provider=PaymentTransaction.Provider.PAYME,
            provider_transaction_id__gt="",
            provider_created_at__gte=from_time,
            provider_created_at__lte=to_time,
        ).order_by("provider_created_at", "pk")
        transactions = [
            {
                "id": payment.provider_transaction_id,
                "time": payment.provider_created_at,
                "amount": int(payment.amount * 100),
                "account": {"payment_id": str(payment.public_id)},
                "create_time": _timestamp_ms(payment.created_at),
                "perform_time": _payme_timestamp(payment.provider_performed_at),
                "cancel_time": _payme_timestamp(payment.provider_cancelled_at),
                "transaction": _payme_transaction(payment),
                "state": _payme_state(payment),
                "reason": payment.provider_cancel_reason,
            }
            for payment in payments
        ]
        return _payme_result(request_id, {"transactions": transactions})

    return _payme_error(request_id, "METHOD_NOT_FOUND")


def _click_response(data, code, message, prepare_id=None, confirm_id=None):
    response = {
        "click_trans_id": data.get("click_trans_id", ""),
        "merchant_trans_id": data.get("merchant_trans_id", ""),
        "error": code,
        "error_note": message,
    }
    if data.get("action") == "0":
        response["merchant_prepare_id"] = prepare_id or ""
    else:
        response["merchant_prepare_id"] = data.get("merchant_prepare_id", "")
        response["merchant_confirm_id"] = confirm_id or ""
    return response


def _click_payment(data):
    try:
        payment_id = int(data.get("merchant_trans_id", ""))
    except (ValueError, TypeError):
        raise BillingError("Payment transaction was not found.")
    try:
        return (
            PaymentTransaction.objects.select_for_update()
            .select_related("invoice")
            .get(
                pk=payment_id,
                provider=PaymentTransaction.Provider.CLICK,
            )
        )
    except PaymentTransaction.DoesNotExist as error:
        raise BillingError("Payment transaction was not found.") from error


def _click_amount_matches(payment, amount_text):
    try:
        amount = Decimal(amount_text).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        return False
    return amount.is_finite() and amount == payment.amount


def _click_validate(data, expected_action):
    required = (
        "click_trans_id",
        "service_id",
        "click_paydoc_id",
        "merchant_trans_id",
        "amount",
        "action",
        "error",
        "error_note",
        "sign_time",
        "sign_string",
    )
    if any(not data.get(field) for field in required if field not in {"error_note"}):
        return _click_response(data, -8, "Error in request from Click")
    if "error_note" not in data:
        return _click_response(data, -8, "Error in request from Click")
    action = data.get("action")
    if action not in {"0", "1"}:
        return _click_response(data, -3, "Action not found")
    if action != expected_action:
        return _click_response(data, -3, "Action not found")
    if action == "1" and not data.get("merchant_prepare_id"):
        return _click_response(data, -8, "Error in request from Click")
    if data.get("service_id") != str(settings.CLICK_SERVICE_ID):
        return _click_response(data, -1, "SIGN CHECK FAILED!")
    if not valid_click_signature(data, action):
        return _click_response(data, -1, "SIGN CHECK FAILED!")
    try:
        int(data["error"])
    except (ValueError, TypeError):
        return _click_response(data, -8, "Error in request from Click")
    return None


@transaction.atomic
def process_click_prepare(data):
    validation_error = _click_validate(data, "0")
    if validation_error:
        return validation_error
    try:
        payment = _click_payment(data)
    except BillingError:
        return _click_response(data, -5, "User does not exist")
    if not _click_amount_matches(payment, data["amount"]):
        return _click_response(data, -2, "Incorrect parameter amount")
    if _expire_unprepared_payment(payment):
        return _click_response(data, -5, "Payment transaction was not found")
    if int(data["error"]) < 0:
        return _click_response(data, -9, "Transaction cancelled")
    if payment.status in {PaymentTransaction.Status.SUCCEEDED, PaymentTransaction.Status.REFUNDED}:
        return _click_response(data, -4, "Already paid")
    if payment.status in {PaymentTransaction.Status.CANCELLED, PaymentTransaction.Status.FAILED}:
        return _click_response(data, -9, "Transaction cancelled")
    click_id = str(data["click_trans_id"])
    if payment.status == PaymentTransaction.Status.PROCESSING:
        if payment.provider_transaction_id != click_id:
            return _click_response(data, -8, "Payment transaction is already prepared")
    else:
        if (
            PaymentTransaction.objects.filter(
                provider=PaymentTransaction.Provider.CLICK,
                provider_transaction_id=click_id,
            )
            .exclude(pk=payment.pk)
            .exists()
        ):
            return _click_response(data, -8, "Payment transaction is already used")
        payment.provider_transaction_id = click_id
        payment.provider_created_at = _timestamp_ms(timezone.now())
        payment.status = PaymentTransaction.Status.PROCESSING
        payment.expires_at = timezone.now() + timedelta(hours=12)
        try:
            with transaction.atomic():
                payment.save(
                    update_fields=(
                        "provider_transaction_id",
                        "provider_created_at",
                        "status",
                        "expires_at",
                        "updated_at",
                    )
                )
        except IntegrityError:
            return _click_response(data, -8, "Payment transaction is already used")
    if invoice_balance(payment.invoice) < payment.amount:
        return _click_response(data, -2, "Incorrect parameter amount")
    return _click_response(data, 0, "Success", prepare_id=payment.pk)


@transaction.atomic
def process_click_complete(data):
    validation_error = _click_validate(data, "1")
    if validation_error:
        return validation_error
    try:
        payment = _click_payment(data)
    except BillingError:
        return _click_response(data, -5, "User does not exist")
    if not _click_amount_matches(payment, data["amount"]):
        return _click_response(data, -2, "Incorrect parameter amount")
    if str(data["merchant_prepare_id"]) != str(payment.pk):
        return _click_response(data, -6, "Transaction not found")
    if payment.status == PaymentTransaction.Status.SUCCEEDED:
        return _click_response(data, -4, "Already paid", confirm_id=payment.pk)
    if payment.status in {PaymentTransaction.Status.CANCELLED, PaymentTransaction.Status.FAILED}:
        return _click_response(data, -9, "Transaction cancelled", confirm_id=payment.pk)
    if (
        payment.status != PaymentTransaction.Status.PROCESSING
        or payment.provider_transaction_id != str(data["click_trans_id"])
    ):
        return _click_response(data, -6, "Transaction not found")

    error_code = int(data["error"])
    if error_code < 0:
        cancel_payment(payment.pk, cancelled_at=_timestamp_ms(timezone.now()))
        return _click_response(data, -9, "Transaction cancelled", confirm_id=payment.pk)
    if error_code != 0:
        return _click_response(data, -8, "Error in request from Click")
    if invoice_balance(payment.invoice) < payment.amount:
        return _click_response(data, -2, "Incorrect parameter amount")
    try:
        settle_payment(
            payment.pk,
            provider_transaction_id=data["click_trans_id"],
            performed_at=_timestamp_ms(timezone.now()),
        )
    except BillingError:
        return _click_response(data, -8, "Unable to complete payment", confirm_id=payment.pk)
    return _click_response(data, 0, "Success", confirm_id=payment.pk)
