from __future__ import annotations

import random
from dataclasses import dataclass
from types import SimpleNamespace

from asteria.core.lifecycle import emit_hook
from asteria.core.values import finite, required_id
from asteria.gameplay import Effect, EffectOperation, GameplaySubject
from asteria.gameplay.formulas import ValueFormula
from asteria.gameplay.tags import sorted_tags


def _coeffs(values):
    result = {}
    for key, value in dict(values or {}).items():
        key = required_id(key, "stat name")
        result[key] = finite(value, "stat coefficient")
    return result


TARGET_OVERRIDES = ("", "random_any", "random_opponent", "random_ally")
MOVE_LIMITS = ("", "goes_on", "only_last", "not_last", "not_twice")


@dataclass(frozen=True, slots=True)
class BattleStatePolicy:
    """Battle-specific application/timing policy for a generic gameplay State.

    State content remains owned by GameplayLibrary/StateDefinition. This policy
    only describes battle admission, action restrictions and lifecycle ticking.
    No poison/stun/silence names are hardcoded by the engine.
    """

    state_id: str
    base_chance: float = 1.0
    source_stat_terms: dict[str, float] = None
    target_stat_terms: dict[str, float] = None
    minimum_chance: float = 0.0
    maximum_chance: float = 1.0
    immune_target_tags: tuple[str, ...] = ()
    duration_multiplier: float = 1.0
    duration_target_stat_terms: dict[str, float] = None
    prevent_action: bool = False
    blocked_ability_tags: tuple[str, ...] = ()
    tick_trigger: str | None = None
    tick_amount: float = 1.0
    remove_triggers: tuple[str, ...] = ()
    # Opt-in: harmful periodic deltas of this state (and the one as it is given) are resolved
    # by the battle's interaction rules with these tags as action tags (e.g. "element.fire").
    # Empty (default): damage-over-time ignores interaction multipliers.
    interaction_tags: tuple[str, ...] = ()
    # only abilities carrying one of these tags may be used (berserk: attacks only); empty = all
    allowed_ability_tags: tuple[str, ...] = ()
    # who the afflicted member's actions hit, whatever was chosen: "" (as aimed),
    # "random_any" (confusion), "random_opponent", "random_ally" (charm)
    target_override: str = ""
    # chance each tick (at ``tick_trigger``) that the member cannot act this turn (paralysis);
    # 0 = only ``prevent_action`` decides
    prevent_chance: float = 0.0
    # chance each tick that the state ends at once, before the member acts (thawing out)
    remove_chance: float = 0.0
    # a random whole duration in ticks (minimum, maximum) instead of the state's own (sleep);
    # () = the state's duration
    duration_range: tuple = ()
    # a state of a group cannot be applied while the member has another of the same group (one
    # main ailment at a time); "" = no group
    exclusive_group: str = ""
    # the state ends with the battle (a flinch, a stance...): not kept on a creature after it
    battle_only: bool = False
    # when ``prevent_chance`` stops the member, this resource of the member changes by this
    # expression (confusion: it hits itself); "" = nothing but the lost turn
    prevent_resource: str = ""
    prevent_amount: str = ""
    # the member cannot run or be switched out while it has this state (Wrap, Mean Look)
    blocks_leaving: bool = False
    # what the member may choose while it has this state, by the move it used last when the
    # state came: "goes_on" (it repeats that move, unasked and at no further use: a rampage, a
    # blow that takes two turns), "only_last" (nothing but that move), "not_last" (anything but
    # that move), "not_twice" (never the move it has just used); "" = no limit
    move_limit: str = ""
    # a share of the health a tick of this state takes goes to whoever stands where the one
    # that gave the state stood (Leech Seed); 0 = none
    source_share: float = 0.0
    # states the member gets when this one runs out by itself (tired after a rampage, asleep
    # after a yawn)
    end_states: tuple = ()
    # put on a side (``apply_states`` to own_side / foe_side) this state lies in wait instead:
    # nobody there has it, and whoever comes in gets the state listed for the layers laid so
    # far (the first for one layer, the second for two...; the last one for any more)
    enter_states: tuple = ()
    # shown in the editor even when empty (left out of the saved data while empty)
    OPTIONAL_DATA = {
        "move_limit": "",
        "source_share": 0.0,
        "end_states": [],
        "enter_states": [],
        "battle_only": False,
        "prevent_resource": "",
        "prevent_amount": "",
        "blocks_leaving": False,
        "interaction_tags": [],
        "allowed_ability_tags": [],
        "target_override": "",
        "prevent_chance": 0.0,
        "remove_chance": 0.0,
        "duration_range": [],
        "exclusive_group": "",
    }

    SCHEMA = "asteria.rpg.battle_state_policy"
    VERSION = 1

    def __init__(
        self,
        state_id,
        *,
        base_chance=1.0,
        source_stat_terms=None,
        target_stat_terms=None,
        minimum_chance=0.0,
        maximum_chance=1.0,
        immune_target_tags=(),
        duration_multiplier=1.0,
        duration_target_stat_terms=None,
        prevent_action=False,
        blocked_ability_tags=(),
        tick_trigger=None,
        tick_amount=1.0,
        remove_triggers=(),
        interaction_tags=(),
        allowed_ability_tags=(),
        target_override="",
        prevent_chance=0.0,
        remove_chance=0.0,
        duration_range=(),
        exclusive_group="",
        battle_only=False,
        prevent_resource="",
        prevent_amount="",
        blocks_leaving=False,
        move_limit="",
        source_share=0.0,
        end_states=(),
        enter_states=(),
    ):
        if move_limit not in MOVE_LIMITS:
            raise ValueError(f"move_limit must be one of {MOVE_LIMITS}")
        object.__setattr__(self, "move_limit", move_limit)
        source_share = finite(source_share, "source_share")
        if source_share < 0:
            raise ValueError("source_share must be >= 0")
        object.__setattr__(self, "source_share", source_share)
        for name, values in (("end_states", end_states), ("enter_states", enter_states)):
            values = tuple(required_id(x, name) for x in values or ())
            object.__setattr__(self, name, values)
        if target_override not in TARGET_OVERRIDES:
            raise ValueError(f"target_override must be one of {TARGET_OVERRIDES}")
        minimum_chance = finite(minimum_chance, "minimum_chance")
        maximum_chance = finite(maximum_chance, "maximum_chance")
        if not 0 <= minimum_chance <= maximum_chance <= 1:
            raise ValueError("chance bounds must satisfy 0 <= min <= max <= 1")
        duration_multiplier = finite(duration_multiplier, "duration_multiplier")
        tick_amount = finite(tick_amount, "tick_amount")
        if duration_multiplier < 0:
            raise ValueError("duration_multiplier must be >= 0")
        if tick_amount <= 0:
            raise ValueError("tick_amount must be > 0")
        if tick_trigger is not None:
            tick_trigger = required_id(tick_trigger, "tick_trigger")
        remove_triggers = tuple(
            sorted({required_id(x, "remove_trigger") for x in remove_triggers})
        )
        object.__setattr__(self, "state_id", required_id(state_id, "state_id"))
        object.__setattr__(self, "base_chance", finite(base_chance, "base_chance"))
        object.__setattr__(self, "source_stat_terms", _coeffs(source_stat_terms))
        object.__setattr__(self, "target_stat_terms", _coeffs(target_stat_terms))
        object.__setattr__(self, "minimum_chance", minimum_chance)
        object.__setattr__(self, "maximum_chance", maximum_chance)
        object.__setattr__(self, "immune_target_tags", sorted_tags(immune_target_tags))
        object.__setattr__(self, "duration_multiplier", duration_multiplier)
        object.__setattr__(self, "duration_target_stat_terms", _coeffs(duration_target_stat_terms))
        object.__setattr__(self, "prevent_action", bool(prevent_action))
        object.__setattr__(self, "blocked_ability_tags", sorted_tags(blocked_ability_tags))
        object.__setattr__(self, "tick_trigger", tick_trigger)
        object.__setattr__(self, "tick_amount", tick_amount)
        object.__setattr__(self, "remove_triggers", remove_triggers)
        object.__setattr__(self, "interaction_tags", sorted_tags(interaction_tags))
        object.__setattr__(self, "allowed_ability_tags", sorted_tags(allowed_ability_tags))
        object.__setattr__(self, "target_override", target_override)
        for name, value in (("prevent_chance", prevent_chance), ("remove_chance", remove_chance)):
            value = finite(value, name)
            if not 0 <= value <= 1:
                raise ValueError(f"{name} must be between 0 and 1")
            object.__setattr__(self, name, value)
        duration_range = tuple(int(x) for x in duration_range or ())
        if duration_range and (
            len(duration_range) != 2 or not 0 <= duration_range[0] <= duration_range[1]
        ):
            raise ValueError("duration_range is (minimum, maximum) ticks with minimum <= maximum")
        object.__setattr__(self, "duration_range", duration_range)
        object.__setattr__(self, "exclusive_group", str(exclusive_group or "").strip())
        object.__setattr__(self, "battle_only", bool(battle_only))
        object.__setattr__(self, "prevent_resource", str(prevent_resource or "").strip())
        object.__setattr__(self, "prevent_amount", str(prevent_amount or "").strip())
        object.__setattr__(self, "blocks_leaving", bool(blocks_leaving))

    def to_data(self):
        return {
            "schema": self.SCHEMA,
            "version": self.VERSION,
            "state_id": self.state_id,
            "base_chance": self.base_chance,
            "source_stat_terms": dict(self.source_stat_terms),
            "target_stat_terms": dict(self.target_stat_terms),
            "minimum_chance": self.minimum_chance,
            "maximum_chance": self.maximum_chance,
            "immune_target_tags": list(self.immune_target_tags),
            "duration_multiplier": self.duration_multiplier,
            "duration_target_stat_terms": dict(self.duration_target_stat_terms),
            "prevent_action": self.prevent_action,
            "blocked_ability_tags": list(self.blocked_ability_tags),
            "tick_trigger": self.tick_trigger,
            "tick_amount": self.tick_amount,
            "remove_triggers": list(self.remove_triggers),
            **({"interaction_tags": list(self.interaction_tags)} if self.interaction_tags else {}),
            **(
                {"allowed_ability_tags": list(self.allowed_ability_tags)}
                if self.allowed_ability_tags
                else {}
            ),
            **({"target_override": self.target_override} if self.target_override else {}),
            **({"prevent_chance": self.prevent_chance} if self.prevent_chance else {}),
            **({"remove_chance": self.remove_chance} if self.remove_chance else {}),
            **({"duration_range": list(self.duration_range)} if self.duration_range else {}),
            **({"exclusive_group": self.exclusive_group} if self.exclusive_group else {}),
            **({"battle_only": True} if self.battle_only else {}),
            **({"prevent_resource": self.prevent_resource} if self.prevent_resource else {}),
            **({"prevent_amount": self.prevent_amount} if self.prevent_amount else {}),
            **({"blocks_leaving": True} if self.blocks_leaving else {}),
            **({"move_limit": self.move_limit} if self.move_limit else {}),
            **({"source_share": self.source_share} if self.source_share else {}),
            **({"end_states": list(self.end_states)} if self.end_states else {}),
            **({"enter_states": list(self.enter_states)} if self.enter_states else {}),
        }

    @classmethod
    def from_data(cls, data):
        if data.get("schema") != cls.SCHEMA or data.get("version") != cls.VERSION:
            raise ValueError("unsupported battle state policy")
        return cls(
            data["state_id"],
            base_chance=data.get("base_chance", 1),
            source_stat_terms=data.get("source_stat_terms", {}),
            target_stat_terms=data.get("target_stat_terms", {}),
            minimum_chance=data.get("minimum_chance", 0),
            maximum_chance=data.get("maximum_chance", 1),
            immune_target_tags=data.get("immune_target_tags", ()),
            duration_multiplier=data.get("duration_multiplier", 1),
            duration_target_stat_terms=data.get("duration_target_stat_terms", {}),
            prevent_action=data.get("prevent_action", False),
            blocked_ability_tags=data.get("blocked_ability_tags", ()),
            tick_trigger=data.get("tick_trigger"),
            tick_amount=data.get("tick_amount", 1),
            remove_triggers=data.get("remove_triggers", ()),
            interaction_tags=data.get("interaction_tags", ()),
            allowed_ability_tags=data.get("allowed_ability_tags", ()),
            target_override=data.get("target_override", ""),
            prevent_chance=data.get("prevent_chance", 0.0),
            remove_chance=data.get("remove_chance", 0.0),
            duration_range=data.get("duration_range", ()),
            exclusive_group=data.get("exclusive_group", ""),
            battle_only=data.get("battle_only", False),
            prevent_resource=data.get("prevent_resource", ""),
            prevent_amount=data.get("prevent_amount", ""),
            blocks_leaving=data.get("blocks_leaving", False),
            move_limit=data.get("move_limit", ""),
            source_share=data.get("source_share", 0.0),
            end_states=data.get("end_states", ()),
            enter_states=data.get("enter_states", ()),
        )


@dataclass(frozen=True, slots=True)
class BattleStateApplicationResult:
    state_id: str
    source_id: str
    target_id: str
    applied: bool
    immune: bool
    chance: float
    roll: float | None
    duration: float | None
    reason: str


@dataclass(frozen=True, slots=True)
class AbilityAvailability:
    allowed: bool
    blocking_states: tuple[str, ...] = ()
    reason: str = ""


class BattleStateRuntime:
    def __init__(self, policies=(), *, hooks=None):
        self.policies = {}
        for policy in policies:
            if not isinstance(policy, BattleStatePolicy):
                raise TypeError("policies must contain BattleStatePolicy values")
            if policy.state_id in self.policies:
                raise ValueError(f"duplicate battle state policy: {policy.state_id}")
            self.policies[policy.state_id] = policy
        self.hooks = hooks
        # Set by BattleRuntime: (member, active_state, policy) -> value_transform or None.
        self.periodic_transform = None
        self.rng = None  # the battle's dice (prevent / remove chances, random durations)
        self._held = {}  # id(subject) -> states that stop it this turn (a prevent_chance hit)

    @staticmethod
    def _stat(subject, name):
        try:
            return subject.stats.get(name)
        except KeyError:
            return 0.0

    def _chance(self, policy, source, target):
        value = policy.base_chance
        for name, coefficient in policy.source_stat_terms.items():
            value += self._stat(source, name) * coefficient
        for name, coefficient in policy.target_stat_terms.items():
            value += self._stat(target, name) * coefficient
        return min(policy.maximum_chance, max(policy.minimum_chance, value))

    def _duration(self, policy, target, rng=None):
        definition = target.states.registry.require(policy.state_id)
        if policy.duration_range:
            low, high = policy.duration_range
            dice = rng if rng is not None else (self.rng or random)
            return float(dice.randint(low, high)) * policy.tick_amount
        multiplier = policy.duration_multiplier
        for name, coefficient in policy.duration_target_stat_terms.items():
            multiplier += self._stat(target, name) * coefficient
        return max(0.0, definition.duration * max(0.0, multiplier))

    def apply(self, state_id, source_id, source, target_id, target, *, rng=None):
        state_id = str(state_id)
        if not isinstance(source, GameplaySubject) or not isinstance(target, GameplaySubject):
            raise TypeError("source and target must be GameplaySubject")
        if target.states is None:
            raise ValueError("target has no StateRuntime")
        policy = self.policies.get(state_id, BattleStatePolicy(state_id))
        if any(target.tags.contains(tag) for tag in policy.immune_target_tags):
            result = BattleStateApplicationResult(
                state_id, str(source_id), str(target_id), False, True, 0.0, None, None, "immune"
            )
            emit_hook(
                self.hooks,
                "rpg.battle.state_resisted",
                source=str(target_id),
                data={"result": result},
            )
            return result
        group = policy.exclusive_group
        if group and target.states is not None:
            for active in target.states.active_states():
                other = self.policies.get(active.state_id)
                if other is not None and other.exclusive_group == group:
                    reason = "already" if active.state_id == state_id else "exclusive"
                    return BattleStateApplicationResult(
                        state_id, str(source_id), str(target_id), False, False, 0.0, None,
                        None, reason,
                    )  # fmt: skip
        chance = self._chance(policy, source, target)
        roller = rng.random if rng is not None else random.random
        roll = float(roller())
        if roll >= chance:
            result = BattleStateApplicationResult(
                state_id,
                str(source_id),
                str(target_id),
                False,
                False,
                chance,
                roll,
                None,
                "resisted",
            )
            emit_hook(
                self.hooks,
                "rpg.battle.state_resisted",
                source=str(target_id),
                data={"result": result},
            )
            return result
        duration = self._duration(policy, target, rng)
        transform = None
        definition = target.states.registry.require(state_id)
        if self.periodic_transform is not None and policy.interaction_tags and definition.on_apply:
            holder = SimpleNamespace(member_id=str(target_id), subject=target)
            given = SimpleNamespace(state_id=state_id, source_id=str(source_id))
            transform = self.periodic_transform(holder, given, policy)
        target.states.apply(
            state_id, duration=duration, source_id=str(source_id), value_transform=transform
        )
        result = BattleStateApplicationResult(
            state_id,
            str(source_id),
            str(target_id),
            True,
            False,
            chance,
            roll,
            duration,
            "applied",
        )
        emit_hook(
            self.hooks, "rpg.battle.state_applied", source=str(target_id), data={"result": result}
        )
        return result

    def turn_availability(self, subject, abilities_tags=()):
        """Whether the member can act at all this turn: a state that only narrows its choice
        leaves it its turn, and one that stops it (asleep) lets a move with one of its
        ``allowed_ability_tags`` through. ``abilities_tags``: the tags of each move it has."""
        if subject.states is None:
            return AbilityAvailability(True)
        blocked = []
        for active in subject.states.active_states():
            policy = self.policies.get(active.state_id)
            if policy is None:
                continue
            held = active.state_id in self._held.get(id(subject), ())
            if not held and not policy.prevent_action:
                continue
            allowed = set(policy.allowed_ability_tags)
            if allowed and any(allowed.intersection(sorted_tags(t)) for t in abilities_tags):
                continue
            blocked.append(active.state_id)
        blocked = tuple(sorted(blocked))
        return AbilityAvailability(not blocked, blocked, "blocked_by_state" if blocked else "")

    def ability_availability(self, subject, ability_tags=()):
        if subject.states is None:
            return AbilityAvailability(True)
        blocked, tags = [], None
        for active in subject.states.active_states():
            policy = self.policies.get(active.state_id)
            if policy is None:
                continue
            if tags is None:  # the tags are read only once a state with a battle policy is on
                tags = set(sorted_tags(ability_tags))
            outside = bool(policy.allowed_ability_tags) and not tags.intersection(
                policy.allowed_ability_tags
            )
            held = active.state_id in self._held.get(id(subject), ())
            stopped = (policy.prevent_action or held) and (
                outside or not policy.allowed_ability_tags
            )
            if stopped or outside or tags.intersection(policy.blocked_ability_tags):
                blocked.append(active.state_id)
        blocked = tuple(sorted(blocked))
        return AbilityAvailability(not blocked, blocked, "blocked_by_state" if blocked else "")

    @staticmethod
    def _hurt_instead(member, policy):
        """What a lost turn costs (confusion: the blow it gives itself)."""
        if not (policy.prevent_resource and policy.prevent_amount):
            return
        amount = ValueFormula(expression=policy.prevent_amount)
        change = EffectOperation("resource_delta", policy.prevent_resource, amount)
        member.subject.states._apply(Effect(f"{policy.state_id}.instead", [change]))

    def leaving_blocked_by(self, subject):
        """The states that keep ``subject`` from running or being switched out."""
        if subject.states is None:
            return ()
        policies = self.policies
        return tuple(
            active.state_id
            for active in subject.states.active_states()
            if active.state_id in policies and policies[active.state_id].blocks_leaving
        )

    def apply_trigger(self, trigger, members):
        trigger = str(trigger)
        expired = []
        for member in sorted(members, key=lambda x: x.member_id):
            states = member.subject.states
            if states is None:
                continue
            dice = self.rng or random
            for active in list(states.active_states()):
                policy = self.policies.get(active.state_id)
                if policy is None:
                    continue
                if policy.tick_trigger == trigger:
                    self._held.get(id(member.subject), set()).discard(active.state_id)
                if policy.tick_trigger == trigger and policy.remove_chance:
                    if dice.random() < policy.remove_chance:  # cured before acting
                        states.remove(active.state_id, run_remove_effects=True)
                        emit_hook(
                            self.hooks,
                            "rpg.battle.state_removed",
                            source=member.member_id,
                            data={"state_id": active.state_id, "trigger": "chance"},
                        )
                        continue
                if trigger in policy.remove_triggers:
                    states.remove(active.state_id, run_remove_effects=True)
                    emit_hook(
                        self.hooks,
                        "rpg.battle.state_removed",
                        source=member.member_id,
                        data={"state_id": active.state_id, "trigger": trigger},
                    )
                    continue
                if policy.tick_trigger != trigger:
                    continue
                transform = None
                if self.periodic_transform is not None and policy.interaction_tags:
                    transform = self.periodic_transform(member, active, policy)
                before = member.subject.resources.to_data()["values"]
                ended = states.advance(
                    active.state_id, policy.tick_amount, value_transform=transform
                )
                after = member.subject.resources.to_data()["values"]
                changes = {
                    name: after[name]["current"] - value["current"]
                    for name, value in before.items()
                    if name in after and after[name]["current"] != value["current"]
                }
                if changes:  # its periodic effect did something (poison...)
                    emit_hook(
                        self.hooks,
                        "rpg.battle.state_ticked",
                        source=member.member_id,
                        data={
                            "state_id": active.state_id,
                            "changes": changes,
                            "source_id": active.source_id,
                        },
                    )
                if not ended and policy.prevent_chance:
                    emit_hook(  # it is still on: "... is confused!", whatever the dice say
                        self.hooks,
                        "rpg.battle.state_turn",
                        source=member.member_id,
                        data={"state_id": active.state_id},
                    )
                    if dice.random() < policy.prevent_chance:  # no turn (fully paralysed)
                        self._held.setdefault(id(member.subject), set()).add(active.state_id)
                        self._hurt_instead(member, policy)
                if ended:
                    expired.append((member.member_id, active.state_id))
                    emit_hook(
                        self.hooks,
                        "rpg.battle.state_expired",
                        source=member.member_id,
                        data={"state_id": active.state_id, "trigger": trigger},
                    )
        return tuple(expired)
