import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, map } from 'rxjs';
import { ApiConfiguration } from './generated/api-configuration';

import { getDriverApiV1DriversDriverIdGet } from './generated/fn/delivery/get-driver-api-v-1-drivers-driver-id-get';
import { getVehicleApiV1VehiclesVehicleIdGet } from './generated/fn/delivery/get-vehicle-api-v-1-vehicles-vehicle-id-get';
import { listDriversApiV1DriversGet } from './generated/fn/delivery/list-drivers-api-v-1-drivers-get';
import { listVehiclesApiV1VehiclesGet } from './generated/fn/delivery/list-vehicles-api-v-1-vehicles-get';
import { registerDriverApiV1DriversPost } from './generated/fn/delivery/register-driver-api-v-1-drivers-post';
import { registerVehicleApiV1VehiclesPost } from './generated/fn/delivery/register-vehicle-api-v-1-vehicles-post';
import { updateDriverAssignmentApiV1DriversDriverIdAssignmentPatch } from './generated/fn/delivery/update-driver-assignment-api-v-1-drivers-driver-id-assignment-patch';
import { updateDriverLicenseApiV1DriversDriverIdLicensePatch } from './generated/fn/delivery/update-driver-license-api-v-1-drivers-driver-id-license-patch';
import { updateDriverStatusApiV1DriversDriverIdStatusPatch } from './generated/fn/delivery/update-driver-status-api-v-1-drivers-driver-id-status-patch';
import { updateVehicleDetailsApiV1VehiclesVehicleIdDetailsPatch } from './generated/fn/delivery/update-vehicle-details-api-v-1-vehicles-vehicle-id-details-patch';
import { updateVehicleStatusApiV1VehiclesVehicleIdStatusPatch } from './generated/fn/delivery/update-vehicle-status-api-v-1-vehicles-vehicle-id-status-patch';
import { planRouteApiV1RoutesPost } from './generated/fn/routes/plan-route-api-v-1-routes-post';
import { listRoutesApiV1RoutesGet } from './generated/fn/routes/list-routes-api-v-1-routes-get';
import { getRouteApiV1RoutesRouteIdGet } from './generated/fn/routes/get-route-api-v-1-routes-route-id-get';
import { updateRouteStatusApiV1RoutesRouteIdStatusPatch } from './generated/fn/routes/update-route-status-api-v-1-routes-route-id-status-patch';
import { assignOrderApiV1RoutesRouteIdAssignOrderPost } from './generated/fn/routes/assign-order-api-v-1-routes-route-id-assign-order-post';
import { loadVehicleForRouteApiV1RoutesRouteIdLoadPost } from './generated/fn/routes/load-vehicle-for-route-api-v-1-routes-route-id-load-post';
import { loadAndDispatchRouteApiV1RoutesRouteIdLoadAndDispatchPost } from './generated/fn/routes/load-and-dispatch-route-api-v-1-routes-route-id-load-and-dispatch-post';
import { completeRouteReconciliationApiV1RoutesRouteIdReconcilePost } from './generated/fn/routes/complete-route-reconciliation-api-v-1-routes-route-id-reconcile-post';
import { optimizeRouteSequenceApiV1RoutesRouteIdOptimizePost } from './generated/fn/routes/optimize-route-sequence-api-v-1-routes-route-id-optimize-post';
import { createRouteApiV1RouteManagementRoutesPost } from './generated/fn/route-management/create-route-api-v-1-route-management-routes-post';
import { copyRouteApiV1RouteManagementRoutesRouteIdCopyPost } from './generated/fn/route-management/copy-route-api-v-1-route-management-routes-route-id-copy-post';
import { searchPlacesApiV1RouteManagementPlacesGet } from './generated/fn/route-management/search-places-api-v-1-route-management-places-get';
import { addressesNeedingLocationApiV1RouteManagementAddressesNeedingLocationGet } from './generated/fn/route-management/addresses-needing-location-api-v-1-route-management-addresses-needing-location-get';
import { listMasterRoutesApiV1RouteManagementMasterRoutesGet } from './generated/fn/route-management/list-master-routes-api-v-1-route-management-master-routes-get';
import { checkMasterRouteCustomersApiV1RouteManagementMasterRoutesCheckCustomersPost } from './generated/fn/route-management/check-master-route-customers-api-v-1-route-management-master-routes-check-customers-post';
import { createMasterRouteApiV1RouteManagementMasterRoutesPost } from './generated/fn/route-management/create-master-route-api-v-1-route-management-master-routes-post';
import { getMasterRouteApiV1RouteManagementMasterRoutesMasterRouteIdGet } from './generated/fn/route-management/get-master-route-api-v-1-route-management-master-routes-master-route-id-get';
import { updateMasterRouteApiV1RouteManagementMasterRoutesMasterRouteIdPut } from './generated/fn/route-management/update-master-route-api-v-1-route-management-master-routes-master-route-id-put';
import { setMasterRouteActiveApiV1RouteManagementMasterRoutesMasterRouteIdActivePut } from './generated/fn/route-management/set-master-route-active-api-v-1-route-management-master-routes-master-route-id-active-put';
import { deleteMasterRouteApiV1RouteManagementMasterRoutesMasterRouteIdDelete } from './generated/fn/route-management/delete-master-route-api-v-1-route-management-master-routes-master-route-id-delete';
import { addMasterRouteMembersApiV1RouteManagementMasterRoutesMasterRouteIdMembersPost } from './generated/fn/route-management/add-master-route-members-api-v-1-route-management-master-routes-master-route-id-members-post';
import { removeMasterRouteMemberApiV1RouteManagementMasterRoutesMasterRouteIdMembersAddressIdDelete } from './generated/fn/route-management/remove-master-route-member-api-v-1-route-management-master-routes-master-route-id-members-address-id-delete';
import { startMasterRouteApiV1RouteManagementMasterRoutesMasterRouteIdStartPost } from './generated/fn/route-management/start-master-route-api-v-1-route-management-master-routes-master-route-id-start-post';
import { declareCashHandoverApiV1CashHandoversPost } from './generated/fn/cash-handovers/declare-cash-handover-api-v-1-cash-handovers-post';

import type { OptimizeRouteResponse } from './generated/models/optimize-route-response';
import type { RouteResponse } from './generated/models/route-response';
import type { RoutePageResponse } from './generated/models/route-page-response';
import type { PlanRouteRequest } from './generated/models/plan-route-request';
import type { DriverResponse } from './generated/models/driver-response';
import type { DriverPageResponse } from './generated/models/driver-page-response';
import type { RegisterDriverRequest } from './generated/models/register-driver-request';
import type { UpdateDriverAssignmentRequest } from './generated/models/update-driver-assignment-request';
import type { UpdateDriverLicenseRequest } from './generated/models/update-driver-license-request';
import type { VehicleResponse } from './generated/models/vehicle-response';
import type { VehiclePageResponse } from './generated/models/vehicle-page-response';
import type { RegisterVehicleRequest } from './generated/models/register-vehicle-request';
import type { UpdateVehicleDetailsRequest } from './generated/models/update-vehicle-details-request';
import type { UpdateRouteStatusRequest } from './generated/models/update-route-status-request';
import type { LoadVehicleRequest } from './generated/models/load-vehicle-request';
import type { LoadAndDispatchRequest } from './generated/models/load-and-dispatch-request';
import type { DeclareCashHandoverRequest } from './generated/models/declare-cash-handover-request';
import type { CreateRouteRequest } from './generated/models/create-route-request';
import type { CopyRouteRequest } from './generated/models/copy-route-request';
import type { MasterRouteRequest } from './generated/models/master-route-request';
import type { MasterRouteResponse } from './generated/models/master-route-response';
import type { MasterRouteListResponse } from './generated/models/master-route-list-response';
import type { MasterRouteDetailResponse } from './generated/models/master-route-detail-response';
import type { MasterRouteMemberResponse } from './generated/models/master-route-member-response';
import type { CheckMasterRouteCustomersRequest } from './generated/models/check-master-route-customers-request';
import type { CheckMasterRouteCustomersResponse } from './generated/models/check-master-route-customers-response';
import type { StartMasterRouteRequest } from './generated/models/start-master-route-request';
import type { PlaceSearchResponse } from './generated/models/place-search-response';
import type { AddressNeedingLocationPageResponse } from './generated/models/address-needing-location-page-response';
import type { CashHandoverResponse } from './generated/models/cash-handover-response';

@Injectable({ providedIn: 'root' })
export class DeliveryService {
  private readonly http = inject(HttpClient);
  private readonly config = inject(ApiConfiguration);

  // ---------------------------------------------------------------------------
  // Driver Operations
  // ---------------------------------------------------------------------------

  registerDriver(request: RegisterDriverRequest): Observable<DriverResponse> {
    return registerDriverApiV1DriversPost(this.http, this.config.rootUrl, {
      body: request,
    }).pipe(map((res) => res.body));
  }

  listDrivers(
    skip = 0,
    limit = 50,
    search?: string,
    status?: string,
    branchId?: string,
  ): Observable<DriverPageResponse> {
    return listDriversApiV1DriversGet(this.http, this.config.rootUrl, {
      skip,
      limit,
      search,
      status,
      branch_id: branchId,
    }).pipe(map((res) => res.body));
  }

  getDriver(driverId: string): Observable<DriverResponse> {
    return getDriverApiV1DriversDriverIdGet(this.http, this.config.rootUrl, {
      driver_id: driverId,
    }).pipe(map((res) => res.body));
  }

  updateDriverStatus(driverId: string, status: string): Observable<DriverResponse> {
    return updateDriverStatusApiV1DriversDriverIdStatusPatch(this.http, this.config.rootUrl, {
      driver_id: driverId,
      body: { status },
    }).pipe(map((res) => res.body));
  }

  updateDriverLicense(
    driverId: string,
    request: UpdateDriverLicenseRequest,
  ): Observable<DriverResponse> {
    return updateDriverLicenseApiV1DriversDriverIdLicensePatch(this.http, this.config.rootUrl, {
      driver_id: driverId,
      body: request,
    }).pipe(map((res) => res.body));
  }

  updateDriverAssignment(
    driverId: string,
    request: UpdateDriverAssignmentRequest,
  ): Observable<DriverResponse> {
    return updateDriverAssignmentApiV1DriversDriverIdAssignmentPatch(
      this.http,
      this.config.rootUrl,
      {
        driver_id: driverId,
        body: request,
      },
    ).pipe(map((res) => res.body));
  }

  // ---------------------------------------------------------------------------
  // Vehicle Operations
  // ---------------------------------------------------------------------------

  registerVehicle(request: RegisterVehicleRequest): Observable<VehicleResponse> {
    return registerVehicleApiV1VehiclesPost(this.http, this.config.rootUrl, {
      body: request,
    }).pipe(map((res) => res.body));
  }

  listVehicles(
    skip = 0,
    limit = 50,
    search?: string,
    status?: string,
    branchId?: string,
  ): Observable<VehiclePageResponse> {
    return listVehiclesApiV1VehiclesGet(this.http, this.config.rootUrl, {
      skip,
      limit,
      search,
      status,
      branch_id: branchId,
    }).pipe(map((res) => res.body));
  }

  getVehicle(vehicleId: string): Observable<VehicleResponse> {
    return getVehicleApiV1VehiclesVehicleIdGet(this.http, this.config.rootUrl, {
      vehicle_id: vehicleId,
    }).pipe(map((res) => res.body));
  }

  updateVehicleStatus(vehicleId: string, status: string): Observable<VehicleResponse> {
    return updateVehicleStatusApiV1VehiclesVehicleIdStatusPatch(this.http, this.config.rootUrl, {
      vehicle_id: vehicleId,
      body: { status },
    }).pipe(map((res) => res.body));
  }

  updateVehicleDetails(
    vehicleId: string,
    request: UpdateVehicleDetailsRequest,
  ): Observable<VehicleResponse> {
    return updateVehicleDetailsApiV1VehiclesVehicleIdDetailsPatch(this.http, this.config.rootUrl, {
      vehicle_id: vehicleId,
      body: request,
    }).pipe(map((res) => res.body));
  }
  // ---------------------------------------------------------------------------
  // Route Operations
  // ---------------------------------------------------------------------------

  planRoute(request: PlanRouteRequest): Observable<RouteResponse> {
    return planRouteApiV1RoutesPost(this.http, this.config.rootUrl, { body: request }).pipe(
      map((res) => res.body),
    );
  }

  listRoutes(
    page = 1,
    pageSize = 50,
    status?: string,
    branchId?: string,
    dateFrom?: string,
    dateTo?: string,
  ): Observable<RoutePageResponse> {
    return listRoutesApiV1RoutesGet(this.http, this.config.rootUrl, {
      page,
      page_size: pageSize,
      status,
      branch_id: branchId,
      date_from: dateFrom,
      date_to: dateTo,
    }).pipe(map((res) => res.body));
  }

  getRoute(routeId: string): Observable<RouteResponse> {
    return getRouteApiV1RoutesRouteIdGet(this.http, this.config.rootUrl, {
      route_id: routeId,
    }).pipe(map((res) => res.body));
  }

  updateRouteStatus(
    routeId: string,
    status: UpdateRouteStatusRequest['status'],
  ): Observable<RouteResponse> {
    return updateRouteStatusApiV1RoutesRouteIdStatusPatch(this.http, this.config.rootUrl, {
      route_id: routeId,
      body: { status },
    }).pipe(map((res) => res.body));
  }

  assignOrderToRoute(routeId: string, orderId: string): Observable<RouteResponse> {
    return assignOrderApiV1RoutesRouteIdAssignOrderPost(this.http, this.config.rootUrl, {
      route_id: routeId,
      body: { order_id: orderId },
    }).pipe(map((res) => res.body));
  }

  loadVehicleForRoute(routeId: string, request: LoadVehicleRequest): Observable<RouteResponse> {
    return loadVehicleForRouteApiV1RoutesRouteIdLoadPost(this.http, this.config.rootUrl, {
      route_id: routeId,
      body: request,
    }).pipe(map((res) => res.body));
  }

  /** The trip sheet in one step: adds the orders, loads the van for them
   * from the godown and releases every order on the trip to the driver. */
  loadAndDispatchRoute(
    routeId: string,
    request: LoadAndDispatchRequest,
  ): Observable<RouteResponse> {
    return loadAndDispatchRouteApiV1RoutesRouteIdLoadAndDispatchPost(
      this.http,
      this.config.rootUrl,
      {
        route_id: routeId,
        body: request,
      },
    ).pipe(map((res) => res.body));
  }

  completeRouteReconciliation(routeId: string): Observable<RouteResponse> {
    return completeRouteReconciliationApiV1RoutesRouteIdReconcilePost(
      this.http,
      this.config.rootUrl,
      {
        route_id: routeId,
      },
    ).pipe(map((res) => res.body));
  }

  /** AI Operational Intelligence, Horizon 1 Stage 5 — nearest-neighbour +
   * 2-opt stop reorder. Applies immediately; `km_saved` is a heuristic
   * straight-line estimate, not a routed-road distance. */
  optimizeRoute(routeId: string): Observable<OptimizeRouteResponse> {
    return optimizeRouteSequenceApiV1RoutesRouteIdOptimizePost(this.http, this.config.rootUrl, {
      route_id: routeId,
    }).pipe(map((res) => res.body));
  }

  declareCashHandover(request: DeclareCashHandoverRequest): Observable<CashHandoverResponse> {
    return declareCashHandoverApiV1CashHandoversPost(this.http, this.config.rootUrl, {
      body: request,
    }).pipe(map((res) => res.body));
  }

  // ---------------------------------------------------------------------------
  // Route management (feature 82)
  // ---------------------------------------------------------------------------

  /** A route with its road, corridor and cutoff; orders on its way join it by themselves. */
  createManagedRoute(request: CreateRouteRequest): Observable<RouteResponse> {
    return createRouteApiV1RouteManagementRoutesPost(this.http, this.config.rootUrl, {
      body: request,
    }).pipe(map((res) => res.body));
  }

  /** Today's route again on another day, with its road, corridor and pincodes. */
  copyManagedRoute(routeId: string, request: CopyRouteRequest): Observable<RouteResponse> {
    return copyRouteApiV1RouteManagementRoutesRouteIdCopyPost(this.http, this.config.rootUrl, {
      route_id: routeId,
      body: request,
    }).pipe(map((res) => res.body));
  }

  /** Place suggestions for a route's start or end (three letters at least). */
  searchPlaces(query: string, limit = 6): Observable<PlaceSearchResponse> {
    return searchPlacesApiV1RouteManagementPlacesGet(this.http, this.config.rootUrl, {
      q: query,
      limit,
    }).pipe(map((res) => res.body));
  }

  /** Delivery addresses with no pin or pincode, which no route can reach. */
  listAddressesNeedingLocation(
    skip = 0,
    limit = 50,
  ): Observable<AddressNeedingLocationPageResponse> {
    return addressesNeedingLocationApiV1RouteManagementAddressesNeedingLocationGet(
      this.http,
      this.config.rootUrl,
      { skip, limit },
    ).pipe(map((res) => res.body));
  }

  // ---------------------------------------------------------------------------
  // Master routes (ADR-084): roads the agency drives again and again
  // ---------------------------------------------------------------------------

  /** The agency's master routes; `day` is the day whose trips are counted. */
  listMasterRoutes(
    options: { day?: string; branchId?: string; isActive?: boolean } = {},
  ): Observable<MasterRouteListResponse> {
    return listMasterRoutesApiV1RouteManagementMasterRoutesGet(this.http, this.config.rootUrl, {
      day: options.day,
      branch_id: options.branchId,
      is_active: options.isActive,
    }).pipe(map((res) => res.body));
  }

  /** One master route with the addresses that always ride it. */
  getMasterRoute(masterRouteId: string, day?: string): Observable<MasterRouteDetailResponse> {
    return getMasterRouteApiV1RouteManagementMasterRoutesMasterRouteIdGet(
      this.http,
      this.config.rootUrl,
      { master_route_id: masterRouteId, day },
    ).pipe(map((res) => res.body));
  }

  /** The addresses behind these customers, each marked inside or outside the road. Saves nothing. */
  checkMasterRouteCustomers(
    request: CheckMasterRouteCustomersRequest,
  ): Observable<CheckMasterRouteCustomersResponse> {
    return checkMasterRouteCustomersApiV1RouteManagementMasterRoutesCheckCustomersPost(
      this.http,
      this.config.rootUrl,
      { body: request },
    ).pipe(map((res) => res.body));
  }

  createMasterRoute(request: MasterRouteRequest): Observable<MasterRouteResponse> {
    return createMasterRouteApiV1RouteManagementMasterRoutesPost(this.http, this.config.rootUrl, {
      body: request,
    }).pipe(map((res) => res.body));
  }

  /** Changes the road and rules; trips already started keep what they copied. */
  updateMasterRoute(
    masterRouteId: string,
    request: MasterRouteRequest,
  ): Observable<MasterRouteResponse> {
    return updateMasterRouteApiV1RouteManagementMasterRoutesMasterRouteIdPut(
      this.http,
      this.config.rootUrl,
      { master_route_id: masterRouteId, body: request },
    ).pipe(map((res) => res.body));
  }

  setMasterRouteActive(masterRouteId: string, isActive: boolean): Observable<MasterRouteResponse> {
    return setMasterRouteActiveApiV1RouteManagementMasterRoutesMasterRouteIdActivePut(
      this.http,
      this.config.rootUrl,
      { master_route_id: masterRouteId, body: { is_active: isActive } },
    ).pipe(map((res) => res.body));
  }

  /** Deletes a master route no trip was ever started from (the server refuses otherwise). */
  deleteMasterRoute(masterRouteId: string): Observable<void> {
    return deleteMasterRouteApiV1RouteManagementMasterRoutesMasterRouteIdDelete(
      this.http,
      this.config.rootUrl,
      { master_route_id: masterRouteId },
    ).pipe(map(() => undefined));
  }

  /** Every address of a customer, or just `addressIds`, always rides the master route. */
  addMasterRouteMembers(
    masterRouteId: string,
    target: { customerId?: string; addressIds?: string[] },
  ): Observable<MasterRouteMemberResponse[]> {
    return addMasterRouteMembersApiV1RouteManagementMasterRoutesMasterRouteIdMembersPost(
      this.http,
      this.config.rootUrl,
      {
        master_route_id: masterRouteId,
        body: { customer_id: target.customerId ?? null, address_ids: target.addressIds ?? [] },
      },
    ).pipe(map((res) => res.body));
  }

  removeMasterRouteMember(masterRouteId: string, addressId: string): Observable<void> {
    return removeMasterRouteMemberApiV1RouteManagementMasterRoutesMasterRouteIdMembersAddressIdDelete(
      this.http,
      this.config.rootUrl,
      { master_route_id: masterRouteId, address_id: addressId },
    ).pipe(map(() => undefined));
  }

  /** Makes the day's trip from a master route, with the day's driver, van and cutoff. */
  startMasterRoute(
    masterRouteId: string,
    request: StartMasterRouteRequest,
  ): Observable<RouteResponse> {
    return startMasterRouteApiV1RouteManagementMasterRoutesMasterRouteIdStartPost(
      this.http,
      this.config.rootUrl,
      { master_route_id: masterRouteId, body: request },
    ).pipe(map((res) => res.body));
  }
}
