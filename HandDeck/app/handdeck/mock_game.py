"""A pretend Star Citizen for demo mode and tests: a pilot in a ship whose switches flip when you press them.

Speaks the same gRPC service as the game (sc.game.telemetry.v1.GameTelemetryService) on 127.0.0.1.
"""
import os
import sys
import threading
import time
from concurrent import futures

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "proto"))

import grpc  # noqa: E402
from sc.game.telemetry.v1 import api_pb2, api_pb2_grpc, types_pb2 as T  # noqa: E402

DEP = T.VehicleComponentDeploymentState


class MockGame(api_pb2_grpc.GameTelemetryServiceServicer):
    def __init__(self, port=0, passphrase="demo"):
        self.passphrase = passphrase
        self.lock = threading.Lock()
        self.fired = []
        self.s = {"gear": DEP.Value("VEHICLE_COMPONENT_DEPLOYMENT_STATE_DEPLOYED"),
                  "vtol": DEP.Value("VEHICLE_COMPONENT_DEPLOYMENT_STATE_RETRACTED"),
                  "lights": False, "coupled": True, "cruise": False, "power": True, "eng": True, "shld": True, "wpn": True,
                  "doors_open": False, "doors_locked": True, "mode": "SCM", "qt": "IDLE", "lamp": False,
                  "gsafe": True, "esp": True, "spdlim": False, "prox": True, "grav": True, "gimbal_locked": False,
                  "seated": True}
        self.pending = []   # (time, key, value) for gear/vtol movement
        self.server = grpc.server(futures.ThreadPoolExecutor(max_workers=8))
        api_pb2_grpc.add_GameTelemetryServiceServicer_to_server(self, self.server)
        self.port = self.server.add_insecure_port("127.0.0.1:%d" % port)
        self.server.start()

    def _auth(self, context):
        md = dict(context.invocation_metadata())
        if md.get("authorization") != "Bearer " + self.passphrase:
            context.abort(grpc.StatusCode.UNAUTHENTICATED, "wrong passphrase")

    ACTIONS = {
        "v_toggle_landing_system", "v_vtol_toggle", "v_lights", "v_light_amplification_toggle", "v_ifcs_vector_decoupling_toggle",
        "v_ifcs_throttle_swap_mode", "v_power_toggle", "v_power_toggle_thrusters", "v_power_toggle_shields", "v_power_toggle_weapons",
        "v_toggle_all_doors", "v_toggle_all_doorlocks", "v_ifcs_toggle_gforce_safety", "v_ifcs_toggle_esp",
        "v_ifcs_speed_limiter_toggle", "v_ifcs_proximity_assist_toggle", "v_ifcs_gravity_compensation_toggle",
        "v_weapon_gimbals_state_toggle", "v_master_mode_set_nav", "v_master_mode_set_scm", "v_toggle_qdrive_engagement",
        "v_flightready", "v_invoke_ping", "v_atc_request", "v_target_hail", "v_emergency_exit", "v_eject",
        "v_enter_remote_turret_1", "v_enter_remote_turret_2", "v_enter_remote_turret_3", "v_set_refuel_mode",
        "v_toggle_all_portlocks", "v_set_scan_mode", "toggleEquipHelmet", "toggle_flashlight", "mobiglas", "v_starmap",
        "visor_wipe", "pc_pit_inventory", "hmd_recenter", "hmd_theater_mode_toggle"}

    def ListTriggerableActions(self, request, context):
        self._auth(context)
        return api_pb2.ListTriggerableActionsResponse(actions=[api_pb2.TriggerableAction(action_name=a, category="demo") for a in sorted(self.ACTIONS)])

    def TriggerGameAction(self, request, context):
        self._auth(context)
        a = request.action_name
        OK = api_pb2.TriggerGameActionStatus.Value("TRIGGER_GAME_ACTION_STATUS_OK")
        if a not in self.ACTIONS:
            return api_pb2.TriggerGameActionResponse(status=api_pb2.TriggerGameActionStatus.Value("TRIGGER_GAME_ACTION_STATUS_UNKNOWN_ACTION"))
        with self.lock:
            self.fired.append(a)
            s = self.s
            flip = {"v_lights": "lights", "v_light_amplification_toggle": "lamp", "v_ifcs_vector_decoupling_toggle": "coupled",
                    "v_ifcs_throttle_swap_mode": "cruise", "v_power_toggle_thrusters": "eng", "v_power_toggle_shields": "shld",
                    "v_power_toggle_weapons": "wpn", "v_toggle_all_doors": "doors_open", "v_toggle_all_doorlocks": "doors_locked",
                    "v_ifcs_toggle_gforce_safety": "gsafe", "v_ifcs_toggle_esp": "esp", "v_ifcs_speed_limiter_toggle": "spdlim",
                    "v_ifcs_proximity_assist_toggle": "prox", "v_ifcs_gravity_compensation_toggle": "grav",
                    "v_weapon_gimbals_state_toggle": "gimbal_locked"}
            if a in flip:
                s[flip[a]] = not s[flip[a]]
            elif a == "v_power_toggle":
                v = not s["power"]
                s["power"] = s["eng"] = s["shld"] = s["wpn"] = v
            elif a in ("v_toggle_landing_system", "v_vtol_toggle"):
                k = "gear" if a == "v_toggle_landing_system" else "vtol"
                down = s[k] == DEP.Value("VEHICLE_COMPONENT_DEPLOYMENT_STATE_DEPLOYED")
                s[k] = DEP.Value("VEHICLE_COMPONENT_DEPLOYMENT_STATE_RETRACTING" if down else "VEHICLE_COMPONENT_DEPLOYMENT_STATE_DEPLOYING")
                self.pending.append((time.time() + 2.0, k, DEP.Value("VEHICLE_COMPONENT_DEPLOYMENT_STATE_RETRACTED" if down else "VEHICLE_COMPONENT_DEPLOYMENT_STATE_DEPLOYED")))
            elif a == "v_master_mode_set_nav":
                s["mode"] = "NAVIGATION"
            elif a == "v_master_mode_set_scm":
                s["mode"] = "SCM"
            elif a == "v_toggle_qdrive_engagement":
                s["qt"] = "IDLE" if s["qt"] == "ALIGNING" else "ALIGNING"
            elif a == "v_emergency_exit":
                s["seated"] = False
        return api_pb2.TriggerGameActionResponse(status=OK)

    def _frame(self, seq):
        with self.lock:
            now = time.time()
            for p in [p for p in self.pending if p[0] <= now]:
                self.s[p[1]] = p[2]
                self.pending.remove(p)
            s = dict(self.s)
        av = lambda on: T.Availability(enabled=on, active=on)  # noqa: E731
        f = api_pb2.TelemetryStreamResponse()
        f.header.sequence = seq
        if s["seated"]:
            v = f.vehicle.state
            v.name, v.class_name, v.manufacturer = "Demo Gladius", "AEGS_Gladius", "Aegis"
            v.lights_enabled = s["lights"]
            v.doors.open_state = T.VehicleDoorState.DoorOpenState.Value("DOOR_OPEN_STATE_OPENED" if s["doors_open"] else "DOOR_OPEN_STATE_CLOSED")
            v.doors.lock_state = T.VehicleDoorState.DoorLockState.Value("DOOR_LOCK_STATE_LOCKED" if s["doors_locked"] else "DOOR_LOCK_STATE_UNLOCKED")
            v.flight.state.gear = s["gear"]
            v.flight.state.is_landed = True
            v.flight.state.vtol = s["vtol"]
            st = v.flight.settings
            st.ifcs_coupled.CopyFrom(av(s["coupled"]))
            st.ifcs_cruise_mode.CopyFrom(av(s["cruise"]))
            st.ifcs_g_safe.CopyFrom(av(s["gsafe"]))
            st.ifcs_esp.CopyFrom(av(s["esp"]))
            st.ifcs_speed_limiter.CopyFrom(av(s["spdlim"]))
            st.ifcs_proximity_assist.CopyFrom(av(s["prox"]))
            st.ifcs_gravity_compensation.CopyFrom(av(s["grav"]))
            st.flight_light_amplification = s["lamp"]
            ins0 = v.flight.instruments
            ins0.speed = 0.0
            ins0.g_meter.current, ins0.g_meter.max = 0.0, 3.9
            ins0.radar_altitude, ins0.vertical_speed_indicator, ins0.heading = 12.0, 0.0, 271.0
            ins0.atmospheric_density = 0.0
            p = v.power
            p.powerplants = p.coolers = p.life_support = p.gravity_generators = p.sensors = p.shield_emitters = s["power"]
            p.engines, p.shield_generators, p.weapons = s["eng"], s["shld"], s["wpn"]
            v.master_mode.mode = T.VehicleMasterMode.Value("VEHICLE_MASTER_MODE_" + s["mode"])
            v.quantum_travel.state = T.QuantumTravelState.Value("QUANTUM_TRAVEL_STATE_" + s["qt"])
            f.weapons.settings.gimbals_locked = s["gimbal_locked"]
            f.actor.state.locomotion = T.ActorLocomotionState.Value("ACTOR_LOCOMOTION_STATE_SEATED")
            f.actor.state.crew_role = T.ActorCrewRole.Value("ACTOR_CREW_ROLE_PILOT")
            f.actor.state.seat_name = "Pilot Seat"
            f.actor.state.operator_mode = T.ActorOperatorMode.Value("ACTOR_OPERATOR_MODE_FLIGHT")
            # gauges for the INFO page
            v.health = 0.97
            v.shields.level = 0.82 if s["shld"] else 0.0
            ins = v.flight.instruments
            ins.hydrogen_fuel, ins.quantum_fuel = 0.64, 0.91
            ins.boost.reserves, ins.boost.output = 0.75, 0.0
            an = v.annunciators
            A = T.VehicleAnnunciator.AnnunciatorState
            an.hit = A.Value("ANNUNCIATOR_STATE_NOMINAL")
            an.prox = A.Value("ANNUNCIATOR_STATE_MINOR_ON" if not s["gear"] == 3 else "ANNUNCIATOR_STATE_NOMINAL")
            an.misl = A.Value("ANNUNCIATOR_STATE_NOMINAL")
            if s["qt"] == "ALIGNING":
                q = v.quantum_travel
                q.destination.display_name = "ArcCorp Mining Area 141"
                q.eta_seconds = 214.0
                q.remaining_distance_m = 61.36e9
        else:
            f.actor.state.locomotion = T.ActorLocomotionState.Value("ACTOR_LOCOMOTION_STATE_ON_FOOT")
        a = f.actor
        a.vitals.health.current, a.vitals.health.max = 100.0, 100.0
        a.vitals.oxygen.current, a.vitals.oxygen.max = 1.0, 1.0
        a.environment.breathable_atmosphere = not s["seated"]
        a.environment.ambient_radiation_rate = 0.0
        a.state.player_name = "ShoGy_HR"
        a.state.crime_stat = 0
        for n in ("Stanton", "ArcCorp", "Area18"):
            a.state.location.hierarchy.add(display_name=n)
        a.state.location.jurisdiction.display_name = "ArcCorp"
        a.state.location.armistice_zone = not s["seated"]
        g = f.game
        g.state = T.GameState.Value("GAME_STATE_IN_GAME")
        g.game_mode = "Persistent Universe"
        g.debug.fps, g.debug.frame_time_ms, g.debug.main_thread_ms, g.debug.render_thread_ms = 72.0, 13.9, 9.1, 7.4
        g.debug.network.ping_ms, g.debug.server.fps = 38.0, 30.0
        a.state.tracked_contract.revision = 1
        if seq > 3:                       # like the game: the details come once per revision, then only the revision
            return f
        c = a.state.tracked_contract.details
        c.title, c.giver_name = "Missing Mining Team", "Recco Battaglia"
        c.objectives_completed, c.objectives_total = 0, 1
        c.current_objective.text = "Find the mining team"
        return f

    def TelemetryStream(self, request, context):
        self._auth(context)
        seq = 0
        while context.is_active():
            seq += 1
            yield self._frame(seq)
            time.sleep(0.05)

    def stop(self):
        self.server.stop(0)
