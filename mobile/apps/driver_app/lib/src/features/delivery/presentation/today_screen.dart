import 'package:api_client/api_client.dart';
import 'package:design_system/design_system.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../i18n/driver_strings.dart';
import '../../cash_handover/data/cash_handover_provider.dart';
import '../../profile/data/profile_provider.dart';
import '../../return_count/data/return_count_provider.dart';
import '../../van_load/data/van_load_provider.dart';
import '../data/active_route_provider.dart';
import 'widgets/location_sharing_card.dart';
import 'widgets/stop_tile.dart';

/// The Driver App's home tab: today's route at a glance — status, progress,
/// the next stop to hit, and the live-location-sharing switch.
class TodayScreen extends ConsumerWidget {
  const TodayScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final routeAsync = ref.watch(activeRouteProvider);

    return Scaffold(
      appBar: AppBar(title: const Text('Today')),
      body: RefreshIndicator(
        onRefresh: () {
          ref.invalidate(routeHistoryProvider);
          ref.invalidate(pendingCashHandoversProvider);
          ref.invalidate(pendingReturnCountsProvider);
          ref.invalidate(myCashInHandProvider);
          ref.invalidate(pendingLoadProvider);
          return ref.refresh(activeRouteProvider.future);
        },
        child: LpgAsyncView<RouteSummary?>(
          value: routeAsync,
          onRetry: () => ref.invalidate(activeRouteProvider),
          // The shell already shows the offline banner, and a notice here
          // would stop the pull-to-refresh list being the direct child.
          showStaleNotice: false,
          // Scrollable, so pull-to-refresh also works while loading: the
          // route hero, its stats and the next stop, where they will be.
          skeleton: ListView(
            physics: const AlwaysScrollableScrollPhysics(),
            padding: LpgSpacing.page,
            children: const [
              LpgSkeletonGroup(
                children: [
                  LpgSkeletonHero(height: 160),
                  LpgSkeletonTileGrid(columns: 3, rows: 1, tileHeight: 72),
                  LpgSkeletonCard(lines: 3),
                ],
              ),
            ],
          ),
          errorBuilder: lpgScrollableError,
          data: (context, route) {
            final pendingCash =
                ref.watch(pendingCashHandoversProvider).value ?? const [];
            final pendingLoad = ref.watch(pendingLoadProvider).value;
            final pendingCounts =
                ref.watch(pendingReturnCountsProvider).value ?? const [];
            final sections = <Widget>[
              if (pendingLoad != null) _PendingLoadCard(route: pendingLoad),
              for (final finished in pendingCounts)
                _PendingReturnCountCard(route: finished),
              for (final view in pendingCash) _PendingCashCard(view: view),
              if (route == null)
                const Padding(
                  padding: EdgeInsets.only(top: LpgSpacing.xxl),
                  child: LpgEmptyState(
                    title: 'Nothing on the road yet',
                    message: 'No route assigned yet.',
                    icon: LpgIcons.truck,
                  ),
                )
              else ...[
                _RouteHero(route: route),
                const LpgSectionHeader(title: 'Up next'),
                _NextStopCard(route: route),
                if (_laterStops(route).isNotEmpty) ...[
                  LpgSectionHeader(
                    title:
                        'Then · ${_laterStops(route).length} more '
                        '${_laterStops(route).length == 1 ? 'stop' : 'stops'}',
                    // A long run is read in full on the Deliveries tab.
                    actionLabel: _laterStops(route).length > _laterStopsShown
                        ? 'See all'
                        : null,
                    onAction: () => context.goNamed('deliveries'),
                  ),
                  _LaterStops(
                    stops: _laterStops(route).take(_laterStopsShown).toList(),
                  ),
                ],
                const _CashInHandCard(),
                const LpgSectionHeader(title: 'Live location'),
                LocationSharingCard(route: route),
              ],
            ];
            // A handful of sections, so build them all eagerly: the live
            // location switch must exist even when it's below the fold.
            return ListView(
              padding: LpgSpacing.page,
              children: [
                for (var i = 0; i < sections.length; i++) ...[
                  if (i > 0) const SizedBox(height: LpgSpacing.md),
                  LpgFadeSlideIn(index: i, child: sections[i]),
                ],
              ],
            );
          },
        ),
      ),
    );
  }
}

LpgStatusSeverity _routeSeverity(String status) => switch (status) {
  'in_progress' => LpgStatusSeverity.warning,
  'completed' || 'reconciled' => LpgStatusSeverity.success,
  'cancelled' => LpgStatusSeverity.danger,
  _ => LpgStatusSeverity.info,
};

/// The headline: how far through today's route the driver is, with the
/// route's date and the van it runs on.
class _RouteHero extends ConsumerWidget {
  const _RouteHero({required this.route});

  final RouteSummary route;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final vehicle = ref.watch(driverProfileProvider).value?.vehicle;
    final day = route.day;
    final subtitle = [
      if (day != null) LpgFormat.date(DateTime(day.year, day.month, day.day)),
      ?route.routeNumber,
      ?route.road,
      if (vehicle != null) vehicle.registrationNumber,
    ].join(' · ');
    // Trips are saved ahead: the one nearest today is shown, and one for a
    // later day must not read as today's.
    final isLater = day != null && day.isAfter(indiaDay(DateTime.now()));
    final colors = context.lpgColors;
    final text = context.lpgText;
    final total = route.stops.length;
    final delivered = route.stops.where((s) => s.status == 'delivered').length;
    final failed = route.stops.where((s) => s.status == 'failed').length;
    final remaining = total - delivered - failed;
    final progress = total == 0 ? 0.0 : delivered / total;

    return LpgHeroCard(
      watermark: LpgIcons.route,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  isLater ? 'Next trip' : "Today's route",
                  style: text.titleSmall?.copyWith(color: colors.heroMuted),
                ),
              ),
              LpgStatusBadge(
                label: LpgFormat.statusLabel(route.status),
                severity: _routeSeverity(route.status),
              ),
            ],
          ),
          if (subtitle.isNotEmpty) ...[
            const SizedBox(height: LpgSpacing.xs),
            Text(
              subtitle,
              style: text.bodySmall?.copyWith(color: colors.heroMuted),
            ),
          ],
          const SizedBox(height: LpgSpacing.md),
          Text(
            '$delivered of $total delivered',
            style: text.headlineSmall?.copyWith(color: colors.onHero),
          ),
          const SizedBox(height: LpgSpacing.smd),
          ClipRRect(
            borderRadius: BorderRadius.circular(LpgRadius.full),
            child: TweenAnimationBuilder<double>(
              tween: Tween(begin: 0, end: progress),
              duration: LpgMotion.large(context),
              curve: LpgMotion.effectsCurve,
              builder: (context, value, _) => LinearProgressIndicator(
                value: value,
                minHeight: LpgSpacing.sm,
                backgroundColor: colors.heroTrack,
                valueColor: AlwaysStoppedAnimation<Color>(colors.onHero),
                semanticsLabel: 'Route progress',
                semanticsValue: '${(progress * 100).round()}%',
              ),
            ),
          ),
          const SizedBox(height: LpgSpacing.md),
          LpgHeroStats(
            stats: [
              LpgHeroStat(
                value: '$delivered',
                label: context.strings.today.stats.delivered,
              ),
              LpgHeroStat(
                value: '$remaining',
                label: context.strings.today.stats.remaining,
              ),
              LpgHeroStat(
                value: '$failed',
                label: context.strings.today.stats.failed,
              ),
            ],
          ),
        ],
      ),
    );
  }
}

/// How many of the later stops Today lists; a run of 30 or 40 would push the
/// next stop's neighbours (cash, live location) off the screen.
const _laterStopsShown = 3;

bool _isOpen(RouteStopSummary s) =>
    s.status != 'delivered' && s.status != 'failed';

/// The stops still to do after the next one, in route order, so the driver
/// sees the whole run and not only the first stop.
List<RouteStopSummary> _laterStops(RouteSummary route) =>
    route.stops.where(_isOpen).skip(1).toList();

class _LaterStops extends StatelessWidget {
  const _LaterStops({required this.stops});

  final List<RouteStopSummary> stops;

  @override
  Widget build(BuildContext context) => LpgGroupedList(
    children: [
      for (final stop in stops)
        StopTile(
          stop: stop,
          onTap: () => context.goNamed(
            'stop',
            pathParameters: {'orderId': stop.orderId},
          ),
        ),
    ],
  );
}

class _NextStopCard extends StatelessWidget {
  const _NextStopCard({required this.route});

  final RouteSummary route;

  @override
  Widget build(BuildContext context) {
    RouteStopSummary? pending;
    for (final s in route.stops) {
      if (s.status != 'delivered' && s.status != 'failed') {
        pending = s;
        break;
      }
    }
    final next = pending;

    if (next == null) {
      return const LpgCard(
        variant: LpgCardVariant.tonal,
        tone: LpgTone.success,
        padding: EdgeInsets.zero,
        child: LpgListTile(
          leadingIcon: LpgIcons.allDone,
          leadingTone: LpgTone.success,
          title: 'All stops done for this route.',
        ),
      );
    }

    void open() =>
        context.goNamed('stop', pathParameters: {'orderId': next.orderId});

    return LpgCard(
      padding: EdgeInsets.zero,
      child: Column(
        children: [
          // The row has 12 of its own padding above it; add 4 so the space
          // above the row matches the 16 below the button.
          Padding(
            padding: const EdgeInsets.only(top: LpgSpacing.xs),
            child: LpgListTile(
              leadingIcon: LpgIcons.navigate,
              title: 'Next stop · Stop ${next.sequenceNumber}',
              subtitle:
                  'Order ${LpgFormat.orderNumber(next.orderNumber, next.orderId)}',
              onTap: open,
            ),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(
              LpgSpacing.md,
              0,
              LpgSpacing.md,
              LpgSpacing.md,
            ),
            child: LpgButton(
              label: 'Open this stop',
              size: LpgButtonSize.large,
              icon: LpgIcons.navigate,
              expand: true,
              onPressed: open,
            ),
          ),
        ],
      ),
    );
  }
}

/// Shown while the office has loaded the van but the driver hasn't checked
/// it yet — their prompt to open the manifest. Soft: it doesn't block
/// departing.
class _PendingLoadCard extends StatelessWidget {
  const _PendingLoadCard({required this.route});

  final RouteSummary route;

  @override
  Widget build(BuildContext context) {
    final total = route.loadedLines.fold<int>(0, (s, l) => s + l.quantity);

    return LpgActionCard(
      tone: LpgTone.info,
      icon: LpgIcons.inventory,
      title: 'Check your van load',
      message: total == 0
          ? "Review today's route manifest"
          : "$total cylinder${total == 1 ? '' : 's'} for today's route",
      onTap: () =>
          context.pushNamed('vanLoad', pathParameters: {'routeId': route.id}),
    );
  }
}

/// Nudge shown once a trip finishes and the van has not been counted: the
/// count is what lets the office settle the trip. The route is gone from
/// `activeRouteProvider` by then, so this is the driver's way back to it.
class _PendingReturnCountCard extends StatelessWidget {
  const _PendingReturnCountCard({required this.route});

  final RouteSummary route;

  @override
  Widget build(BuildContext context) {
    final day = route.day;
    return LpgActionCard(
      icon: LpgIcons.cylinder,
      title: 'Count your van',
      message:
          'Your ${day == null ? '' : '${LpgFormat.date(day)} '}trip is '
          'finished. Count the cylinders left on the van so the office '
          'can close the trip.',
      actionLabel: 'Count van',
      onTap: () => context.pushNamed(
        'returnCount',
        pathParameters: {'routeId': route.id},
      ),
    );
  }
}

/// Nudge shown once a route finishes and its cash still needs declaring —
/// the route is gone from `activeRouteProvider` by then, so this is the
/// driver's way back to it.
class _PendingCashCard extends StatelessWidget {
  const _PendingCashCard({required this.view});

  final RouteCashHandover view;

  @override
  Widget build(BuildContext context) {
    return LpgActionCard(
      icon: LpgIcons.handover,
      title: 'Cash reconciliation pending',
      message:
          'Declare ${LpgFormat.currency(view.expectedAmount)} from your '
          '${LpgFormat.date(view.routeDate)} route',
      actionLabel: 'Declare',
      onTap: () => context.pushNamed(
        'cashHandover',
        pathParameters: {'routeId': view.routeId},
      ),
    );
  }
}

/// What the driver is carrying right now: cash to hand over and UPI already
/// in the agency's account (ADR-066). Hidden when there is nothing.
class _CashInHandCard extends ConsumerWidget {
  const _CashInHandCard();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final held = ref.watch(myCashInHandProvider).value;
    if (held == null || (held.cashAmount <= 0 && held.upiAmount <= 0)) {
      return const SizedBox.shrink();
    }
    return LpgMetricTile(
      label: 'Cash in hand',
      value: LpgFormat.currency(held.cashAmount),
      icon: LpgIcons.cash,
      illustration: LpgIllustration.wallet,
      tone: LpgTone.info,
      caption: held.upiAmount > 0
          ? '${LpgFormat.currency(held.upiAmount)} paid by UPI, not yours to hand over'
          : 'Collected since your last handover',
    );
  }
}
