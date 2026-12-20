import 'package:api_client/api_client.dart';
import 'package:design_system/design_system.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../i18n/driver_strings.dart';
import '../../../offline/delivery_mutations.dart';
import '../../../offline/pending_sync.dart';
import '../../van_load/data/van_load_provider.dart';
import '../data/return_count_provider.dart';

/// End-of-trip van count. The driver counts what is physically on the van —
/// the screen shows no expected figure, so the count is honest — and the
/// office approves it, which is what lets the trip be settled. Reached from
/// the Today "Count your van" nudge; a full-screen task above the shell.
class ReturnCountScreen extends ConsumerStatefulWidget {
  const ReturnCountScreen({super.key, required this.routeId});

  final String routeId;

  @override
  ConsumerState<ReturnCountScreen> createState() => _ReturnCountScreenState();
}

class _ReturnCountScreenState extends ConsumerState<ReturnCountScreen> {
  final Map<String, TextEditingController> _controllers = {};
  bool _submitting = false;
  String? _error;

  static String _key(ReturnCountSlot slot) =>
      '${slot.cylinderTypeId}|${slot.status}';

  TextEditingController _controllerFor(ReturnCountSlot slot) =>
      _controllers.putIfAbsent(_key(slot), TextEditingController.new);

  @override
  void dispose() {
    for (final controller in _controllers.values) {
      controller.dispose();
    }
    super.dispose();
  }

  Future<void> _submit(RouteReturnCount count) async {
    final lines = <ReturnCountLine>[];
    for (final slot in count.slots) {
      final quantity = int.tryParse(_controllerFor(slot).text.trim());
      if (quantity == null || quantity < 0) {
        setState(() => _error = context.strings.returnCount.enterEveryLine);
        return;
      }
      lines.add(
        ReturnCountLine(
          cylinderTypeId: slot.cylinderTypeId,
          status: slot.status,
          actualQuantity: quantity,
        ),
      );
    }

    final confirmed = await LpgFeedback.confirm(
      context,
      title: context.strings.returnCount.confirmTitle,
      message: context.strings.returnCount.confirmMessage(
        total: lines.fold<int>(0, (sum, l) => sum + l.actualQuantity),
      ),
    );
    if (confirmed != true || !mounted) return;

    setState(() {
      _submitting = true;
      _error = null;
    });
    try {
      await ref
          .read(deliveryMutationsProvider)
          .submitReturnCount(routeId: widget.routeId, lines: lines);
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _submitting = false;
        _error = context.strings.returnCount.sendFailed(error: '$e');
      });
      return;
    }
    if (!mounted) return;
    ref.invalidate(pendingReturnCountsProvider);
    ref.invalidate(routeReturnCountProvider(widget.routeId));
    LpgFeedback.showToast(
      context,
      context.strings.returnCount.sent,
      tone: LpgTone.success,
    );
    setState(() => _submitting = false);
  }

  @override
  Widget build(BuildContext context) {
    final countAsync = ref.watch(routeReturnCountProvider(widget.routeId));
    final names = ref.watch(cylinderTypeNamesProvider).value ?? const {};
    final queued =
        ref
            .watch(pendingSyncAggregatesProvider)
            .value
            ?.contains(widget.routeId) ??
        false;

    return Scaffold(
      appBar: AppBar(title: Text(context.strings.returnCount.title)),
      body: countAsync.when(
        loading: () => const LpgSkeletonList(itemCount: 3),
        error: (err, _) => LpgErrorState(
          message: context.strings.returnCount.loadFailed(error: '$err'),
          onRetry: () =>
              ref.invalidate(routeReturnCountProvider(widget.routeId)),
        ),
        data: (count) {
          if (queued || count.isPending) {
            final strings = context.strings.returnCount;
            return LpgEmptyState(
              title: queued ? strings.queued.title : strings.pending.title,
              message: queued
                  ? strings.queued.message
                  : strings.pending.message,
              icon: queued ? LpgIcons.upload : LpgIcons.pending,
              tone: LpgTone.info,
            );
          }
          if (count.isApproved) {
            return LpgEmptyState(
              title: context.strings.returnCount.approved.title,
              message: context.strings.returnCount.approved.message,
              icon: LpgIcons.successFilled,
              tone: LpgTone.success,
            );
          }
          return _Form(
            count: count,
            names: names,
            controllerFor: _controllerFor,
            error: _error,
            submitting: _submitting,
            onChanged: () => setState(() => _error = null),
            onSubmit: () => _submit(count),
          );
        },
      ),
    );
  }
}

class _Form extends StatelessWidget {
  const _Form({
    required this.count,
    required this.names,
    required this.controllerFor,
    required this.error,
    required this.submitting,
    required this.onChanged,
    required this.onSubmit,
  });

  final RouteReturnCount count;
  final Map<String, String> names;
  final TextEditingController Function(ReturnCountSlot) controllerFor;
  final String? error;
  final bool submitting;
  final VoidCallback onChanged;
  final VoidCallback onSubmit;

  @override
  Widget build(BuildContext context) {
    final colors = context.lpgColors;
    final text = context.lpgText;

    return ListView(
      padding: LpgSpacing.page,
      children: [
        if (error != null) ...[
          LpgBanner(tone: LpgTone.danger, message: error!),
          const SizedBox(height: LpgSpacing.md),
        ],
        LpgBanner(
          tone: LpgTone.info,
          icon: LpgIcons.cylinder,
          message: context.strings.returnCount.intro,
        ),
        const SizedBox(height: LpgSpacing.md),
        if (count.slots.isEmpty)
          Text(
            context.strings.returnCount.nothingOnVan,
            style: text.bodyMedium?.copyWith(color: colors.textSecondary),
          )
        else
          LpgGroupedList(
            children: [
              for (final slot in count.slots)
                Padding(
                  padding: const EdgeInsets.symmetric(
                    horizontal: LpgSpacing.md,
                    vertical: LpgSpacing.sm,
                  ),
                  child: LpgTextField(
                    label:
                        '${names[slot.cylinderTypeId] ?? 'Cylinder'} · '
                        '${returnCountStatusLabel(slot.status)}',
                    hintText: context.strings.returnCount.fieldHint,
                    controller: controllerFor(slot),
                    keyboardType: TextInputType.number,
                    inputFormatters: [FilteringTextInputFormatter.digitsOnly],
                    onChanged: (_) => onChanged(),
                  ),
                ),
            ],
          ),
        const SizedBox(height: LpgSpacing.xl),
        if (count.slots.isNotEmpty)
          LpgButton(
            label: context.strings.returnCount.send,
            icon: LpgIcons.check,
            expand: true,
            isLoading: submitting,
            onPressed: submitting ? null : onSubmit,
          ),
      ],
    );
  }
}
