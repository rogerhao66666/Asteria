"""An encounter's turning points (``EncounterDefinition.battle_phases``): when one's conditions
hold it runs once - lines, music, another form, moves, states, healing, commands - and may end
the battle there."""

from __future__ import annotations

from asteria.events import WorldCommand
from asteria.rpg.characters.pets import PetRecord


class BattlePhasesMixin:
    """Running the phases of the battle's encounter, and the endings they can bring."""

    # defaults until a battle sets them (code may read them first)
    _phases_run = frozenset()
    _rounds_fought = 0
    _between_rounds = False  # a round the host planned is over, the next is being chosen

    def _begin_phases(self):
        self._phases_run = set()
        self._rounds_fought, self._between_rounds = 0, False
        self._hold_foes()

    # -- the round -------------------------------------------------------------------------------
    def battle_round(self):
        """The round being fought, or being chosen for (1 = the first)."""
        if self._rounds_fought:
            return self._rounds_fought + (1 if self._between_rounds else 0)
        return 1 if self.battle is None else max(1, self.battle.turn_queue.round_index)

    def close_round(self):
        """The host finished a round it had planned (``plan_round``): the phases of the next
        one may begin before anyone chooses."""
        self._between_rounds = True
        return self.run_battle_phases()

    # -- phases ----------------------------------------------------------------------------------
    def _battle_phases(self):
        encounter = self.project.rpg_database.encounters.get(self.encounter_id or "")
        phases = getattr(encounter, "battle_phases", ()) or ()
        return tuple(p for p in phases if p.phase_id not in self._phases_run and p.conditioned())

    def _phase_foes(self, phase):
        """The foes a phase is about: the one it names, else those on the stage."""
        if phase.foe:
            if phase.foe > len(self._enemy_ids):
                return ()
            return (f"{self._enemy_ids[phase.foe - 1]}:{phase.foe}",)
        return self.stage_ids("enemies") or self.active_enemy_ids()

    def _health(self, member_id):
        resource = self.rules.knockout_resource_id
        pool = self.battle.member(member_id).subject.resources
        if not resource or not pool.contains(resource):
            return None
        return pool.get(resource)

    def _hold_foes(self):
        """The floor each foe's health has now: the share of a phase still to come that asks to
        ``hold`` it there, else nothing."""
        if self.battle is None:
            return
        floors = {}
        for phase in self._battle_phases():
            if not phase.hold or not phase.below:
                continue
            about = self._phase_foes(phase) if phase.foe else [
                m.member_id for m in self.battle.parties["enemies"].members
            ]  # fmt: skip
            for member_id in about:
                floors[member_id] = max(phase.below, floors.get(member_id, 0.0))
        for member in self.battle.parties["enemies"].members:
            health = self._health(member.member_id)
            if health is None or (member.member_id not in floors and health.minimum <= 0):
                continue
            floor = floors.get(member.member_id, 0.0) * health.maximum
            health.minimum = min(max(1.0, float(int(floor))) if floor else 0.0, health.current)

    def _phase_due(self, phase):
        """``(True, the foe it is about)`` when everything the phase names holds now."""
        battle = self.battle
        if phase.from_round and self.battle_round() < phase.from_round:
            return False, None
        if phase.when_switch and not self.save.event_context.get_switch(phase.when_switch):
            return False, None
        if phase.fallen:
            down = [
                m
                for m in battle.parties["enemies"].members
                if (health := self._health(m.member_id)) is not None and health.current <= 0
            ]
            if len(down) < phase.fallen:
                return False, None
        standing = [
            m
            for m in self._phase_foes(phase)
            if m in battle.members and battle.is_active(battle.member(m))
        ]
        if phase.below:
            for member_id in standing:
                health = self._health(member_id)
                if health is not None and health.current <= phase.below * health.maximum + 1e-6:
                    return True, member_id
            return False, None
        if phase.foe and not standing:
            return False, None  # the foe it is about is not on the stage
        return True, (standing[0] if standing else None)

    def run_battle_phases(self):
        """Run every phase whose time has come, in their order; returns their ids."""
        done = []
        if self.battle is None or self.mode != "battle":
            return ()
        for phase in self._battle_phases():
            due, foe = self._phase_due(phase)
            if not due:
                continue
            self._phases_run.add(phase.phase_id)
            done.append(phase.phase_id)
            self._run_phase(phase, foe)
            if self.battle is None:
                return tuple(done)
        if done:
            self._hold_foes()
        return tuple(done)

    def _run_phase(self, phase, foe):
        health = self._health(foe) if foe else None
        self._log(
            "phase",
            member_id=foe or "",
            data={
                "phase_id": phase.phase_id,
                "lines": tuple(
                    self.encounter_word(line, "phase", phase.phase_id, f"line{number}")
                    for number, line in enumerate(phase.lines, 1)
                ),
                "music": phase.music,
                "becomes": phase.pet_species_id if foe else "",
                "from": self._phase_species(foe),
                "maximum": health.maximum if health is not None else 0.0,
                "ending": phase.ending,
            },
        )
        if foe is not None:
            self._change_foe(phase, foe)
        if phase.sets_switch:
            self.save.event_context.set_switch(phase.sets_switch, True)
        for command in phase.commands:
            args = {
                k: v.replace("@foe", str(foe or "")) if isinstance(v, str) else v
                for k, v in command["args"].items()
            }
            self.world_commands.dispatch(WorldCommand(command["command"], args))
        if phase.ending and self.battle is not None:
            self._end_by_event(phase.ending)

    def _phase_species(self, foe):
        record = self.foe_record(foe) if foe else None
        return record.species_id if record is not None else ""

    def _change_foe(self, phase, foe):
        battle = self.battle
        if phase.pet_species_id and self.foe_record(foe) is not None:
            self._turn_into(foe, phase.pet_species_id, phase.phase_id)
        if phase.moves:
            battle.set_member_abilities(foe, phase.moves)
            record = self.foe_record(foe)
            if record is not None:
                record.moves = list(phase.moves)
        states = battle.member(foe).subject.states
        for state_id in phase.lose_states:
            if states is not None and states.get(state_id) is not None:
                states.remove(state_id)
                self._log("state_removed", member_id=foe, data={"state": state_id})
        health = self._health(foe)
        if phase.heal and health is not None:
            health.set_current(min(health.maximum, health.current + phase.heal * health.maximum))
        for state_id in phase.gain_states:
            result = battle.apply_state(state_id, foe, foe)
            self._log(
                "state_applied",
                member_id=foe,
                data={"state": state_id, "applied": result.applied, "reason": result.reason,
                      "chance": 1.0, "source": foe},
            )  # fmt: skip
        pool = battle.member(foe).subject.resources
        for name, amount in phase.resource_changes.items():
            if pool.contains(name):
                pool.change(name, amount)
            elif battle.battle_resources.get(foe, name) is not None:
                battle.battle_resources.change(foe, name, amount, trigger="rpg.session.phase")
        self._log("phase_changed", member_id=foe, data={"phase_id": phase.phase_id})

    def _turn_into(self, member_id, species_id, form_id):
        """A creature becomes another species where it stands: its share of health, its states
        and its battle counters stay; its moves are the new species' at its level."""
        battle = self.battle
        old_record = self.foe_record(member_id)
        old = battle.member(member_id).subject
        species = self.project.rpg_database.pet_species.get(species_id)
        if species is None:
            return
        rules = self.pet_rules
        record = PetRecord(
            old_record.instance_id,
            species_id,
            old_record.nickname,
            old_record.level,
            genes=dict(old_record.genes),
            gender=old_record.gender,
            trait_id=old_record.trait_id,
            held_item_id=old_record.held_item_id,
            variant=old_record.variant,
        )
        if rules is not None and rules.max_moves:
            record.moves = list(record.known_moves(species, rules.max_moves))
        if not self.pet_moves(record):
            record.moves = list(old_record.moves)
        unit = self._creature_unit(member_id, battle.member(member_id).side, record, species)
        new = unit.subject
        resource = self.rules.knockout_resource_id
        for name in old.resources.names():
            if not new.resources.contains(name):
                continue
            before, after = old.resources.get(name), new.resources.get(name)
            if name == resource:
                share = before.current / before.maximum if before.maximum else 1.0
                after.set_current(max(1.0, round(share * after.maximum)))
            elif name in (self.rules.battle_counters or {}):
                after.set_current(before.current)
        for active in () if old.states is None else tuple(old.states.active_states()):
            if new.states is not None and new.states.get(active.state_id) is None:
                new.states.apply(active.state_id, source_id=active.source_id)
        self._species_foes[member_id] = record
        self._copied.pop(str(member_id), None)
        self._own_moves.pop(str(member_id), None)
        battle.transform(member_id, unit, form_id=form_id)
        self._remember_tags(member_id)
        self._triggers.pop(str(member_id), None)
        self._sync_weather_tags()
        self.world.note_enemy(species_id, "seen")

    # -- endings ---------------------------------------------------------------------------------
    def _end_by_event(self, ending):
        """A phase ends the battle: ``won`` (the foes left withdraw, the win counts as any),
        ``lost`` (the player's side can fight no more) or ``ended`` (it just stops)."""
        side = {"won": "enemies", "lost": "heroes"}.get(ending)
        if side is None:
            self.leave_battle("ended")
            return
        for member in tuple(self.battle.parties[side].members):
            if self.battle.standing(member):
                self.battle.benched.discard(member.member_id)
                self.battle.remove_combatant(
                    member.member_id, state_id="withdrawn", reason="battle_phase"
                )

    def leave_battle(self, outcome):
        """Back on the field with nothing won and nothing lost (an escape, a battle stopped)."""
        self.last_battle_outcome = str(outcome)
        self._settle_moves()
        self._write_battle_heroes_to_save()
        self._log("battle_finished", data={"winning_sides": (), "defeated_sides": ()})
        self.mode = "field"
        self.battle = None
        self.encounter_id = None
        self._enemy_ids = ()
        self.interaction.reset()


__all__ = ["BattlePhasesMixin"]
