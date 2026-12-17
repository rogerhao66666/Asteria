"""When a trained foe calls its creature back: rules an encounter names as Properties.

``move_ai.switch_matchup``
    Out when it is badly matched: what it can do to the creatures facing it is well below what
    they can do to it, and one on the bench stands clearly better.
``move_ai.switch_hurt``
    Out when the next blow could fell it and it is low on health, for one in better shape.
``move_ai.switch_limit:<n>``
    At most ``n`` such changes a battle (3 when left out).

Nothing here rolls dice: the same battle makes the same choices.
"""

from __future__ import annotations

from asteria.rpg.battle.move_choice import best_damage

MATCHUP, HURT, LIMIT = "move_ai.switch_matchup", "move_ai.switch_hurt", "move_ai.switch_limit:"
DEFAULT_LIMIT = 3
BAD_MATCH = -0.2  # a match worth less than this (shares of health a turn) is a bad one
BETTER_BY = 0.25  # how much better the one on the bench must stand
LOW_HEALTH = 0.35


def switch_rules_of(tags):
    """``(by matchup, when hurt, limit)`` of an encounter's tags."""
    tags = tuple(tags or ())
    limit = DEFAULT_LIMIT
    for tag in tags:
        if tag.startswith(LIMIT) and tag[len(LIMIT) :].strip().isdigit():
            limit = int(tag[len(LIMIT) :])
    return MATCHUP in tags, HURT in tags, limit


def _share(game, member_id, amount, *, now=False):
    resource = game.rules.knockout_resource_id
    pool = game.battle.member(member_id).subject.resources
    top = pool.current(resource) if now else pool.maximum(resource)
    return min(1.0, amount / top) if top > 0 else 0.0


def _taken(game, member_id, opponents):
    """The share of its top health the worst single blow would take from ``member_id``."""
    return max((_share(game, member_id, best_damage(game, o, member_id)) for o in opponents),
               default=0.0)  # fmt: skip


def match_value(game, member_id, opponents):
    """How ``member_id`` stands against ``opponents``: the best share of health it takes in one
    blow less the worst it would lose (-1 to 1)."""
    dealt = max((_share(game, o, best_damage(game, member_id, o)) for o in opponents), default=0.0)
    return dealt - _taken(game, member_id, opponents)


def choose_switch(game, member_id, bench, opponents, rules):
    """The benched creature to send in for ``member_id`` now, or None to stay."""
    by_matchup, when_hurt, _limit = rules
    resource = game.rules.knockout_resource_id
    if not bench or not opponents or not resource:
        return None
    values = {m: match_value(game, m, opponents) for m in bench}
    best = max(bench, key=lambda m: values[m])  # the first of equals, in the team's order
    if by_matchup:
        own = match_value(game, member_id, opponents)
        if own < BAD_MATCH and values[best] >= own + BETTER_BY:
            return best
    if when_hurt:
        pool = game.battle.member(member_id).subject.resources
        share = pool.current(resource) / (pool.maximum(resource) or 1.0)
        blow = max((best_damage(game, o, member_id) for o in opponents), default=0.0)
        if share <= LOW_HEALTH and blow >= pool.current(resource):
            fit = [m for m in bench if _health(game, m, resource) > share]
            if fit:
                return max(fit, key=lambda m: values[m])
    return None


def _health(game, member_id, resource):
    pool = game.battle.member(member_id).subject.resources
    return pool.current(resource) / (pool.maximum(resource) or 1.0)


__all__ = ["choose_switch", "match_value", "switch_rules_of"]
