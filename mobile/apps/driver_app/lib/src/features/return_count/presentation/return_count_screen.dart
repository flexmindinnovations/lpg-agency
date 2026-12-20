import 'package:api_client/api_client.dart';
import 'package:design_system/design_system.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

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
        setState(
          () => _error = 'Enter a number for every line. Type 0 if none.',
        );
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
      title: 'Send your count',
      message:
          'You counted ${lines.fold<int>(0, (sum, l) => sum + l.actualQuantity)} '
          'cylinders on the van. The office will check it. Send it?',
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
        _error = "Couldn't send your count: $e";
      });
      return;
    }
    if (!mounted) return;
    ref.invalidate(pendingReturnCountsProvider);
    ref.invalidate(routeReturnCountProvider(widget.routeId));
    LpgFeedback.showToast(
      context,
      'Count sent to the office.',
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
      appBar: AppBar(title: const Text('Count your van')),
      body: countAsync.when(
        loading: () => const LpgSkeletonList(itemCount: 3),
        error: (err, _) => LpgErrorState(
          message: 'Could not load this route.\n$err',
          onRetry: () =>
              ref.invalidate(routeReturnCountProvider(widget.routeId)),
        ),
        data: (count) {
          if (queued || count.isPending) {
            return LpgEmptyState(
              title: queued ? 'Queued' : 'Waiting for the office',
              message: queued
                  ? 'Your count is saved.\nIt will be sent once you are back '
                        'online.'
                  : 'Your count is with the office. They will check it, '
                        'then the trip can be settled.',
              icon: queued ? LpgIcons.upload : LpgIcons.pending,
              tone: LpgTone.info,
            );
          }
          if (count.isApproved) {
            return const LpgEmptyState(
              title: 'Count approved',
              message: 'The office approved the count. Nothing more to do.',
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
          message:
              'Trip finished. Count every cylinder still on the van and '
              'type how many you see. The office checks it against the books.',
        ),
        const SizedBox(height: LpgSpacing.md),
        if (count.slots.isEmpty)
          Text(
            'The books show nothing on this van. Tell the office if you '
            'still have cylinders on board.',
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
                    hintText: 'How many?',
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
            label: 'Send count',
            icon: LpgIcons.check,
            expand: true,
            isLoading: submitting,
            onPressed: submitting ? null : onSubmit,
          ),
      ],
    );
  }
}
