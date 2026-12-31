import 'package:api_client/api_client.dart';
import 'package:design_system/design_system.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../../i18n/customer_strings.dart';
import '../../../providers.dart';
import '../data/order_payments_provider.dart';

/// "Pay online" for one order (ADR-053), shared by the order and invoice
/// detail screens.
///
/// Payment happens on Razorpay's hosted page in the browser, so there is no
/// card or UPI form in the app. The server remembers every try (and reuses the
/// payment link that is still open), so nothing is kept on the phone: when this
/// section opens, and when the customer returns to the app, an open payment is
/// re-checked with the backend automatically. A try that failed shows why, with
/// "Try again"; the "Check payment status" button re-checks on demand. Built only from
/// design-system components (`LpgCard`, `LpgListTile`, `LpgButton`,
/// `LpgFeedback`) so it follows the app's theme.
class PayOnlineSection extends ConsumerStatefulWidget {
  const PayOnlineSection({
    super.key,
    required this.orderId,
    required this.canPay,
    this.onPaid,
  });

  final String orderId;

  /// Whether the parent screen considers anything payable right now.
  final bool canPay;

  /// Called after a payment is confirmed, so the parent can refetch.
  final VoidCallback? onPaid;

  @override
  ConsumerState<PayOnlineSection> createState() => _PayOnlineSectionState();
}

class _PayOnlineSectionState extends ConsumerState<PayOnlineSection>
    with WidgetsBindingObserver {
  /// Which action is running ('pay' or 'check'); only its button spins.
  String? _action;
  bool get _busy => _action != null;

  /// The open payment was re-checked once when this section appeared.
  bool _autoChecked = false;

  /// The payment link still waiting to be paid, if any. It comes from the
  /// server's list, so it survives the app being closed (and shows on another
  /// device); it is `null` until that list has loaded.
  OnlinePaymentResponse? get _openPayment => ref
      .read(orderPaymentsProvider(widget.orderId))
      .asData
      ?.value
      .where((p) => p.isOpen)
      .firstOrNull;

  /// Why the last attempt to start a payment failed, shown under the
  /// button until the next attempt — a toast alone was gone before most
  /// customers read it (CA-17).
  String? _startError;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed && _openPayment != null) {
      _checkStatus(quiet: true);
    }
  }

  Future<void> _pay() async {
    if (_busy) return;
    setState(() {
      _action = 'pay';
      _startError = null;
    });
    final result = await ref
        .read(paymentApiProvider)
        .createPaymentLink(widget.orderId);
    if (!mounted) return;

    await result.when(
      onSuccess: (payment) async {
        // The new (or reused) link is the open payment from now on.
        ref.invalidate(orderPaymentsProvider(widget.orderId));
        final opened = await launchUrl(
          Uri.parse(payment.paymentUrl),
          mode: LaunchMode.externalApplication,
        );
        if (!opened && mounted) {
          setState(
            () => _startError =
                'Could not open the payment page. Please try again, or pay '
                'the driver on delivery.',
          );
        }
      },
      onFailure: (failure) async {
        if (failure.errorCode == 'SERVICE_UNAVAILABLE') {
          // No gateway after all: stop offering it on this screen.
          ref.invalidate(onlinePaymentAvailableProvider);
        }
        setState(
          () => _startError =
              "Online payment isn't available right now (${failure.message}). "
              'You can pay the driver on delivery.',
        );
      },
    );
    if (mounted) setState(() => _action = null);
  }

  /// The agency's UPI QR and bank details for this order's balance
  /// (ADR-066): scan it in any UPI app, or pay by bank transfer.
  Future<void> _showUpiQr() async {
    final api = ref.read(paymentApiProvider);
    final qr = await api.getUpiQr(orderId: widget.orderId);
    final profile = await api.getPaymentProfile();
    if (!mounted) return;
    final upi = qr.when(onSuccess: (v) => v, onFailure: (_) => null);
    final bank = profile.when(onSuccess: (v) => v, onFailure: (_) => null);
    if (upi == null && (bank == null || !bank.hasBankDetails)) {
      _showMessage(
        'UPI payment is not set up for this agency yet.',
        tone: LpgTone.warning,
      );
      return;
    }
    await LpgFeedback.showSheet<void>(
      context,
      title: 'Pay by UPI',
      builder: (_) => SingleChildScrollView(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (upi != null)
              LpgUpiQrCard(
                png: upi.png,
                amountText: LpgFormat.currency(upi.amount),
                payeeName: upi.payeeName,
                upiId: upi.upiId,
              ),
            if (bank != null && bank.hasBankDetails) ...[
              const SizedBox(height: LpgSpacing.md),
              LpgCard(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    LpgSectionHeader.compact(
                      title: context
                          .strings
                          .payments
                          .onlineSection
                          .bankTransferTitle,
                    ),
                    const SizedBox(height: LpgSpacing.sm),
                    Text(bank.accountHolder),
                    Text('${bank.bankName} ${bank.branch}'.trim()),
                    Text('A/c ${bank.accountNumber}'),
                    Text('IFSC ${bank.ifsc}'),
                  ],
                ),
              ),
            ],
            const SizedBox(height: LpgSpacing.md),
            Text(
              'Tell the driver once you have paid. The agency confirms the '
              'payment on its side.',
              textAlign: TextAlign.center,
              style: context.lpgText.bodySmall?.copyWith(
                color: context.lpgColors.textSecondary,
              ),
            ),
          ],
        ),
      ),
    );
  }

  Future<void> _checkStatus({bool quiet = false}) async {
    final open = _openPayment;
    if (open == null || _busy) return;
    setState(() => _action = 'check');
    final result = await ref
        .read(paymentApiProvider)
        .refreshPayment(open.onlinePaymentId);
    if (!mounted) return;
    setState(() => _action = null);

    result.when(
      onSuccess: (payment) {
        ref.invalidate(orderPaymentsProvider(widget.orderId));
        final text = context.strings.payments.onlineSection;
        if (payment.isPaid) {
          widget.onPaid?.call();
          _showMessage(text.received, tone: LpgTone.success);
        } else if (!quiet) {
          _showMessage(
            payment.isOpen
                ? text.notReceivedYet
                : text.linkClosed(status: payment.status),
            tone: LpgTone.warning,
          );
        }
      },
      onFailure: (failure) {
        if (!quiet) {
          _showMessage(
            context.strings.payments.onlineSection.checkFailed(
              message: failure.message,
            ),
            tone: LpgTone.danger,
          );
        }
      },
    );
  }

  void _showMessage(String message, {LpgTone tone = LpgTone.neutral}) {
    LpgFeedback.showToast(context, message, tone: tone);
  }

  @override
  Widget build(BuildContext context) {
    final colors = context.lpgColors;
    final text = context.lpgText;
    final payments =
        ref.watch(orderPaymentsProvider(widget.orderId)).asData?.value ??
        const <OnlinePaymentResponse>[];
    final strings = context.strings.payments.onlineSection;
    final paid = payments.where((p) => p.isPaid).toList();
    final open = payments.where((p) => p.isOpen).firstOrNull;
    final failed = open != null && open.failedAttempts > 0;
    final failureReason = failed ? open.failureReason : null;
    final available =
        ref.watch(onlinePaymentAvailableProvider).asData?.value ?? false;
    final showPayButton = widget.canPay && available && paid.isEmpty;

    final showUpi = widget.canPay && paid.isEmpty;

    if (paid.isEmpty && !showPayButton && !showUpi) {
      return const SizedBox.shrink();
    }

    // Re-check a payment left open (the app was closed, or the customer left
    // this screen) once, as soon as it is known.
    if (!_autoChecked && widget.canPay && open != null) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted || _autoChecked || _busy) return;
        _autoChecked = true;
        _checkStatus(quiet: true);
      });
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (final payment in paid)
          Padding(
            padding: const EdgeInsets.only(bottom: LpgSpacing.smd),
            child: LpgCard(
              padding: const EdgeInsets.symmetric(vertical: LpgSpacing.xs),
              child: Column(
                children: [
                  LpgListTile(
                    leadingIcon: LpgIcons.verified,
                    leadingTone: LpgTone.success,
                    title: strings.paidTitle,
                    subtitle: _paidSubtitle(context, payment),
                    trailing: Text(
                      LpgFormat.currency(payment.amount),
                      style: text.titleSmall?.copyWith(
                        color: colors.statusSuccess,
                      ),
                    ),
                  ),
                  if (payment.providerPaymentId case final id?)
                    _PaymentIdRow(
                      paymentId: id,
                      onCopied: () => _showMessage(strings.paymentIdCopied),
                    ),
                ],
              ),
            ),
          ),
        if (open != null && widget.canPay && paid.isEmpty) ...[
          LpgBanner(
            tone: failed ? LpgTone.danger : LpgTone.info,
            title: failed ? strings.failedTitle : strings.waitingTitle,
            message: failed ? strings.failedBody : strings.waitingBody,
          ),
          if (failureReason case final reason?)
            Padding(
              padding: const EdgeInsets.only(top: LpgSpacing.xs),
              child: Text(
                strings.failedReason(reason: reason),
                style: text.bodySmall?.copyWith(color: colors.textSecondary),
              ),
            ),
          const SizedBox(height: LpgSpacing.smd),
        ],
        if (showPayButton) ...[
          LpgButton(
            label: failed ? strings.tryAgain : strings.payOnline,
            icon: LpgIcons.wallet,
            expand: true,
            isLoading: _action == 'pay',
            onPressed: _busy ? null : _pay,
          ),
          if (_startError case final error?) ...[
            const SizedBox(height: LpgSpacing.smd),
            LpgBanner(tone: LpgTone.danger, message: error),
          ],
          if (open != null) ...[
            const SizedBox(height: LpgSpacing.smd),
            LpgButton(
              label: strings.checkStatus,
              icon: LpgIcons.sync,
              variant: LpgButtonVariant.secondary,
              expand: true,
              isLoading: _action == 'check',
              onPressed: _busy ? null : _checkStatus,
            ),
          ],
          const SizedBox(height: LpgSpacing.sm),
          Row(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              Icon(
                LpgIcons.security,
                size: LpgSizes.iconSm,
                color: colors.textSecondary,
              ),
              const SizedBox(width: LpgSpacing.xs),
              Flexible(
                child: Text(
                  'UPI, cards, net banking and wallets, secured by Razorpay.',
                  textAlign: TextAlign.center,
                  style: text.bodySmall?.copyWith(color: colors.textSecondary),
                ),
              ),
            ],
          ),
        ],
        if (showUpi) ...[
          if (showPayButton) const SizedBox(height: LpgSpacing.smd),
          LpgButton(
            label: 'Pay by UPI QR',
            icon: LpgIcons.qrCode,
            variant: LpgButtonVariant.secondary,
            expand: true,
            onPressed: _showUpiQr,
          ),
        ],
        const SizedBox(height: LpgSpacing.md),
      ],
    );
  }
}

/// "Visa credit card ending 4242" (or the bare method), and when it was paid.
String? _paidSubtitle(BuildContext context, OnlinePaymentResponse payment) {
  final strings = context.strings.payments.onlineSection;
  final method = payment.paymentMethod;
  final how =
      payment.methodDetail ??
      (method == null ? null : strings.paidVia(method: method.toUpperCase()));
  final paidAt = payment.paidAt;
  final when = paidAt == null
      ? null
      : strings.paidOn(when: LpgFormat.dateTime(paidAt.toLocal()));
  final parts = [how, when].whereType<String>();
  return parts.isEmpty ? null : parts.join('\n');
}

/// The gateway's payment id, with a tap to copy it: what to quote to the
/// agency or a bank about this payment.
class _PaymentIdRow extends StatelessWidget {
  const _PaymentIdRow({required this.paymentId, required this.onCopied});

  final String paymentId;
  final VoidCallback onCopied;

  @override
  Widget build(BuildContext context) {
    final colors = context.lpgColors;
    return InkWell(
      onTap: () async {
        await Clipboard.setData(ClipboardData(text: paymentId));
        onCopied();
      },
      borderRadius: BorderRadius.circular(LpgRadius.sm),
      child: Padding(
        padding: const EdgeInsets.symmetric(
          horizontal: LpgSpacing.md,
          vertical: LpgSpacing.sm,
        ),
        child: Row(
          children: [
            Expanded(
              child: Text(
                context.strings.payments.onlineSection.paymentId(id: paymentId),
                style: context.lpgText.bodySmall?.copyWith(
                  color: colors.textSecondary,
                ),
              ),
            ),
            const SizedBox(width: LpgSpacing.xs),
            Icon(
              LpgIcons.copy,
              size: LpgSizes.iconSm,
              color: colors.textSecondary,
            ),
          ],
        ),
      ),
    );
  }
}
