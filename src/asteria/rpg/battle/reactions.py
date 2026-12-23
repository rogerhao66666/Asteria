from __future__ import annotations

from dataclasses import dataclass
from heapq import heappop, heappush

from asteria.core.lifecycle import emit_hook
from asteria.core.values import finite, required_id
from asteria.gameplay.expressions import SubjectView, compile_expression, evaluate
from asteria.gameplay.tags import sorted_tags


def reaction_word_key(reaction_id):
    """The locale-table key of what a reaction says (its ``message``)."""
    return f"data.reaction.{reaction_id}.message"


@dataclass(frozen=True, slots=True)
class ReactionDefinition:
    """Project-authored reaction rule.

    ``trigger`` is when it is asked: ``rpg.battle.after_action`` (someone's action is done),
    ``rpg.battle.entered`` (the event's source came onto the stage), ``rpg.battle.turn_settled``
    (a member's turn is over; asked for everyone standing), ``rpg.battle.round_settled`` (the
    round is over, the same way), ``rpg.battle.state_applied`` (the source got a state; its
    target is who gave it, the tags ``state.<id>`` and the state's own) and ``rpg.battle.fell``
    (the source fell; its target is who struck it). In the settled ones each member is the
    event's source in turn, so the reactor is ``event_source`` with ``allow_self``.

    Selector/policy names are intentionally open strings. Asteria ships useful
    built-ins, while projects/plugins may register additional resolvers without
    changing engine schemas.
    """

    reaction_id: str
    trigger: str
    reactor_selector: str
    target_selector: str = "event_source"
    ability_id: str | None = None
    priority: int = 0
    required_tags: tuple[str, ...] = ()
    blocked_tags: tuple[str, ...] = ()
    require_can_act: bool = True
    allow_self: bool = False
    max_per_chain: int = 1
    action_target_policy: str = "preserve"
    # tags the reacting member itself must carry (a stance, a state); written only when set
    reactor_tags: tuple[str, ...] = ()
    # an expression that must come out other than 0 (``source`` = the reacting member,
    # ``target`` = the first it would act on), e.g. source.ratio("hp") <= 0.5
    condition: str = ""
    # how often it comes when everything else fits (1 = always)
    chance: float = 1.0
    # the item the reacting creature holds is used up by it (a berry eaten)
    uses_held_item: bool = False
    # said before it happens; {name} = the reacting member, {trait} and {item} = what it has
    message: str = ""
    # written to the data only when set
    OPTIONAL_DATA = {
        "reactor_tags": [],
        "condition": "",
        "chance": 1.0,
        "uses_held_item": False,
        "message": "",
    }

    SCHEMA = "asteria.rpg.reaction_definition"
    VERSION = 1

    def __init__(
        self,
        reaction_id,
        trigger,
        reactor_selector,
        *,
        target_selector="event_source",
        ability_id=None,
        priority=0,
        required_tags=(),
        blocked_tags=(),
        require_can_act=True,
        allow_self=False,
        max_per_chain=1,
        action_target_policy="preserve",
        reactor_tags=(),
        condition="",
        chance=1.0,
        uses_held_item=False,
        message="",
    ):
        condition = str(condition or "").strip()
        if condition:
            compile_expression(condition)
        object.__setattr__(self, "condition", condition)
        chance = finite(chance, "chance")
        if not 0 <= chance <= 1:
            raise ValueError("chance must be between 0 and 1")
        object.__setattr__(self, "chance", chance)
        object.__setattr__(self, "uses_held_item", bool(uses_held_item))
        object.__setattr__(self, "message", str(message or "").strip())
        object.__setattr__(self, "reactor_tags", sorted_tags(reactor_tags))
        object.__setattr__(self, "reaction_id", required_id(reaction_id, "reaction_id"))
        object.__setattr__(self, "trigger", required_id(trigger, "trigger"))
        object.__setattr__(
            self, "reactor_selector", required_id(reactor_selector, "reactor_selector")
        )
        object.__setattr__(
            self, "target_selector", required_id(target_selector, "target_selector")
        )
        object.__setattr__(
            self,
            "ability_id",
            None if ability_id is None else required_id(ability_id, "ability_id"),
        )
        object.__setattr__(self, "priority", int(priority))
        object.__setattr__(self, "required_tags", sorted_tags(required_tags))
        object.__setattr__(self, "blocked_tags", sorted_tags(blocked_tags))
        object.__setattr__(self, "require_can_act", bool(require_can_act))
        object.__setattr__(self, "allow_self", bool(allow_self))
        count = int(max_per_chain)
        if count < 1:
            raise ValueError("max_per_chain must be >= 1")
        object.__setattr__(self, "max_per_chain", count)
        object.__setattr__(
            self, "action_target_policy", required_id(action_target_policy, "action_target_policy")
        )

    def matches(self, trigger, tags):
        if self.trigger != str(trigger):
            return False
        values = set(sorted_tags(tags))
        return set(self.required_tags).issubset(values) and not set(
            self.blocked_tags
        ).intersection(values)

    def to_data(self):
        return {
            "schema": self.SCHEMA,
            "version": self.VERSION,
            "reaction_id": self.reaction_id,
            "trigger": self.trigger,
            "reactor_selector": self.reactor_selector,
            "target_selector": self.target_selector,
            "ability_id": self.ability_id,
            "priority": self.priority,
            "required_tags": list(self.required_tags),
            "blocked_tags": list(self.blocked_tags),
            "require_can_act": self.require_can_act,
            "allow_self": self.allow_self,
            "max_per_chain": self.max_per_chain,
            "action_target_policy": self.action_target_policy,
            **({"reactor_tags": list(self.reactor_tags)} if self.reactor_tags else {}),
            **({"condition": self.condition} if self.condition else {}),
            **({"chance": self.chance} if self.chance != 1.0 else {}),
            **({"uses_held_item": True} if self.uses_held_item else {}),
            **({"message": self.message} if self.message else {}),
        }

    @classmethod
    def from_data(cls, data):
        if data.get("schema") != cls.SCHEMA or data.get("version") != cls.VERSION:
            raise ValueError("unsupported reaction definition")
        return cls(
            data["reaction_id"],
            data["trigger"],
            data["reactor_selector"],
            target_selector=data.get("target_selector", "event_source"),
            ability_id=data.get("ability_id"),
            priority=data.get("priority", 0),
            required_tags=data.get("required_tags", ()),
            blocked_tags=data.get("blocked_tags", ()),
            require_can_act=data.get("require_can_act", True),
            allow_self=data.get("allow_self", False),
            max_per_chain=data.get("max_per_chain", 1),
            action_target_policy=data.get("action_target_policy", "preserve"),
            reactor_tags=data.get("reactor_tags", ()),
            condition=data.get("condition", ""),
            chance=data.get("chance", 1.0),
            uses_held_item=data.get("uses_held_item", False),
            message=data.get("message", ""),
        )


@dataclass(frozen=True, slots=True)
class ReactionEvent:
    trigger: str
    source_id: str
    target_ids: tuple[str, ...]
    tags: tuple[str, ...] = ()
    depth: int = 0


@dataclass(frozen=True, slots=True)
class ReactionRequest:
    reaction_id: str
    reactor_id: str
    ability_id: str | None
    target_ids: tuple[str, ...]
    priority: int
    depth: int
    action_target_policy: str


@dataclass(frozen=True, slots=True)
class ReactionChainResult:
    requests: tuple[ReactionRequest, ...]
    action_results: tuple[object, ...]
    suppressed: tuple[str, ...]
    final_target_ids: tuple[str, ...]


class ReactionRuntime:
    """Deterministic reaction queue with bounded recursion/chain execution."""

    def __init__(
        self,
        definitions=(),
        *,
        hooks=None,
        max_depth=16,
        max_reactions=256,
        selector_resolvers=None,
    ):
        self.definitions = {}
        for definition in definitions:
            if not isinstance(definition, ReactionDefinition):
                raise TypeError("definitions must contain ReactionDefinition values")
            if definition.reaction_id in self.definitions:
                raise ValueError(f"duplicate reaction: {definition.reaction_id}")
            self.definitions[definition.reaction_id] = definition
        self._ordered_cache = None  # (definition values, those values in queue order)
        self.hooks = hooks
        self.max_depth = int(max_depth)
        self.max_reactions = int(max_reactions)
        if self.max_depth < 0 or self.max_reactions < 1:
            raise ValueError("invalid reaction limits")
        self.selector_resolvers = dict(selector_resolvers or {})

    def _reactors(self, battle, selector, event):
        custom = self.selector_resolvers.get(selector)
        if custom is not None:
            return tuple(custom(battle, event))
        source = battle.member(event.source_id)
        targets = [battle.member(x) for x in event.target_ids if x in battle.members]
        if selector == "event_source":
            return (source.member_id,)
        if selector == "event_targets":
            return tuple(x.member_id for x in targets)
        if selector == "allies_of_source":
            return tuple(
                sorted(x.member_id for x in battle.members.values() if x.side == source.side)
            )
        if selector == "allies_of_source_except_source":
            return tuple(
                sorted(
                    x.member_id
                    for x in battle.members.values()
                    if x.side == source.side and x.member_id != source.member_id
                )
            )
        if selector == "opponents_of_source":
            return tuple(
                sorted(x.member_id for x in battle.members.values() if x.side != source.side)
            )
        if selector == "allies_of_targets":
            sides = {x.side for x in targets}
            return tuple(sorted(x.member_id for x in battle.members.values() if x.side in sides))
        if selector == "allies_of_targets_except_targets":
            sides = {x.side for x in targets}
            target_ids = {x.member_id for x in targets}
            return tuple(
                sorted(
                    x.member_id
                    for x in battle.members.values()
                    if x.side in sides and x.member_id not in target_ids
                )
            )
        if selector == "all_present":
            return tuple(
                sorted(
                    x.member_id
                    for x in battle.members.values()
                    if battle.combatants.state(x.member_id).present
                )
            )
        raise KeyError(f"unknown reactor selector: {selector}")

    def _ordered_definitions(self):
        """Definitions by (-priority, reaction_id), re-sorted only when ``definitions`` holds
        different values (definitions are frozen, so equal values sort the same)."""
        values = tuple(self.definitions.values())
        cached = self._ordered_cache
        if cached is None or cached[0] != values:
            cached = (values, tuple(sorted(values, key=lambda x: (-x.priority, x.reaction_id))))
            self._ordered_cache = cached
        return cached[1]

    def _targets(self, battle, selector, event, reactor_id):
        custom = self.selector_resolvers.get(selector)
        if custom is not None:
            return tuple(custom(battle, event, reactor_id))
        if selector == "event_source":
            return (event.source_id,)
        if selector == "event_targets":
            return tuple(event.target_ids)
        if selector == "reactor":
            return (reactor_id,)
        if selector == "first_event_target":
            return tuple(event.target_ids[:1])
        if selector in ("opponents_of_reactor", "allies_of_reactor"):
            side = battle.member(reactor_id).side
            others = selector == "opponents_of_reactor"
            return tuple(
                sorted(
                    x.member_id
                    for x in battle.members.values()
                    if (x.side != side) == others and battle.can_act(x.member_id)
                )
            )
        raise KeyError(f"unknown target selector: {selector}")

    def _wanted(self, battle, definition, reactor_id, target_ids, rng):
        """The definition's own condition and chance, asked when its turn comes."""
        if definition.condition:
            mine = battle.member(reactor_id).subject
            other = battle.members.get(target_ids[0]) if target_ids else None
            names = {
                "source": SubjectView(mine),
                "target": SubjectView(other.subject if other is not None else mine),
            }
            if not evaluate(definition.condition, names, rng):
                return False
        return definition.chance >= 1.0 or rng.random() < definition.chance

    @staticmethod
    def _act(battle, definition, action, rng):
        """The reaction's ability, whoever knows it: a trait's or an item's answer is no move
        of the creature's own; without ``require_can_act`` no state stops it."""
        granted, ignoring = battle.granted_abilities, battle.ignoring_states
        battle.granted_abilities = {*granted, (action.actor_id, action.ability_id)}
        battle.ignoring_states = not definition.require_can_act
        try:
            return battle.execute(action, rng=rng)
        finally:
            battle.granted_abilities, battle.ignoring_states = granted, ignoring

    def resolve(self, battle, trigger, source_id, target_ids=(), *, tags=(), rng=None):
        from asteria.rpg.battle.runtime_types import BattleAction

        event = ReactionEvent(
            required_id(trigger, "trigger"),
            required_id(source_id, "source_id"),
            tuple(str(x) for x in target_ids),
            sorted_tags(tags),
            0,
        )
        queue = []
        sequence = 0
        counts = {}
        executed = []
        results = []
        suppressed = []
        final_target_ids = tuple(event.target_ids)

        def enqueue(ev):
            nonlocal sequence
            if ev.depth > self.max_depth:
                suppressed.append("max_depth")
                return
            for definition in self._ordered_definitions():
                if not definition.matches(ev.trigger, ev.tags):
                    continue
                for reactor_id in self._reactors(battle, definition.reactor_selector, ev):
                    if reactor_id not in battle.members:
                        continue
                    if not definition.allow_self and reactor_id == ev.source_id:
                        continue
                    if definition.require_can_act and not battle.can_act(reactor_id):
                        continue
                    if definition.reactor_tags and not all(
                        battle.member(reactor_id).subject.tags.contains(t)
                        for t in definition.reactor_tags
                    ):
                        continue
                    key = (definition.reaction_id, reactor_id)
                    if counts.get(key, 0) >= definition.max_per_chain:
                        continue
                    target_values = self._targets(
                        battle, definition.target_selector, ev, reactor_id
                    )
                    request = ReactionRequest(
                        definition.reaction_id,
                        reactor_id,
                        definition.ability_id,
                        target_values,
                        definition.priority,
                        ev.depth,
                        definition.action_target_policy,
                    )
                    heappush(
                        queue,
                        (
                            -definition.priority,
                            sequence,
                            definition.reaction_id,
                            reactor_id,
                            request,
                        ),
                    )
                    sequence += 1

        enqueue(event)
        while queue and len(executed) < self.max_reactions:
            _, _, _, _, request = heappop(queue)
            definition = self.definitions[request.reaction_id]
            key = (request.reaction_id, request.reactor_id)
            if counts.get(key, 0) >= definition.max_per_chain:
                continue
            if definition.require_can_act and not battle.can_act(request.reactor_id):
                suppressed.append(f"inactive:{request.reactor_id}")
                continue
            if request.ability_id is not None and request.target_ids:
                check = battle.resolve_targets(
                    request.reactor_id, request.ability_id, request.target_ids, rng=rng
                )
                if definition.require_can_act:
                    can = battle.ability_availability(request.reactor_id, request.ability_id)
                    if not can.allowed:  # asleep, silenced...
                        suppressed.append(f"blocked:{request.reactor_id}")
                        continue
                if not check.valid:  # the blow it answers already felled its target
                    suppressed.append(f"no_target:{request.reactor_id}")
                    continue
            dice = battle.rng if rng is None else rng
            if not self._wanted(battle, definition, request.reactor_id, request.target_ids, dice):
                continue
            counts[key] = counts.get(key, 0) + 1
            executed.append(request)
            emit_hook(
                self.hooks,
                "rpg.battle.reaction_started",
                source=request.reactor_id,
                data={"request": request},
            )
            if request.action_target_policy == "replace_event_targets_with_reactor":
                final_target_ids = (request.reactor_id,)
            elif request.action_target_policy != "preserve":
                custom = self.selector_resolvers.get(request.action_target_policy)
                if custom is None:
                    raise KeyError(f"unknown action target policy: {request.action_target_policy}")
                final_target_ids = tuple(custom(battle, event, request.reactor_id))
            action_result = None
            if request.ability_id is not None:
                action_result = self._act(
                    battle,
                    definition,
                    BattleAction(request.reactor_id, request.ability_id, request.target_ids),
                    rng,
                )
                results.append(action_result)
                nested = ReactionEvent(
                    "rpg.battle.after_action",
                    request.reactor_id,
                    request.target_ids,
                    sorted_tags((*event.tags, "reaction", f"reaction.{request.reaction_id}")),
                    request.depth + 1,
                )
                enqueue(nested)
            emit_hook(
                self.hooks,
                "rpg.battle.reaction_finished",
                source=request.reactor_id,
                data={"request": request, "result": action_result},
            )
        if queue:
            suppressed.append("max_reactions")
        chain = ReactionChainResult(
            tuple(executed), tuple(results), tuple(suppressed), tuple(final_target_ids)
        )
        emit_hook(
            self.hooks,
            "rpg.battle.reaction_chain_finished",
            source=source_id,
            data={"result": chain},
        )
        return chain
