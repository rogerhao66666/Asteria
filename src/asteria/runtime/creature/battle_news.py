"""The lines of what moves bring besides their blow: sides, copies, items, changes, refusals."""

from __future__ import annotations


class BattleNewsMixin:
    """Battle log entries of ``runtime.session.move_effects`` as the battle's story."""

    MOVE_NEWS = {
        "side_state": "_tell_side_state",
        "shared": "_tell_health",
        "trigger": "_tell_health",
        "reaction_line": "_tell_reaction",
        "disobeyed": "_tell_disobeyed",
        "move_refused": "_tell_refused",
        "move_failed": "_tell_failed",
        "copied": "_tell_copied",
        "held_item": "_tell_held_item",
        "driven_off": "_tell_driven_off",
        "foe_fled": "_tell_foe_fled",
    }

    def _tell_failed(self, _entry=None, _data=None):
        self.say(self.tr("creature.but_it_failed", "But it failed!"))

    def _tell_health(self, entry, _data):
        member = entry.member_id
        if self.game.battle is not None and member in self.game.battle.members:
            self.act("hp", values={member: self._hp(member)})
            self._faint_if_down(member)

    def _tell_side_state(self, entry, data):
        """A state of a whole side began, ended or was taken away."""
        state_id, moment = data.get("state", ""), data.get("moment", "")
        if moment == "already":
            self._tell_failed()
            return
        if data.get("side") == "enemies":
            side = self.tr("creature.their_side", "the foe's side")
        else:
            side = self.tr("creature.your_side", "your side")
        label = self.game.name_of(self.game.project.gameplay_library.states.get(state_id), "")
        words = dict(state=label or state_id, side=side)
        if moment == "applied":
            line = self.tr("creature.side_applied", "{state} now lies\non {side}!", **words)
        elif moment == "ended":
            line = self.tr("creature.side_ended", "{state} on\n{side} wore off!", **words)
        else:
            line = self.tr("creature.side_removed", "{state} on\n{side} is gone!", **words)
        line = self._state_line(state_id, moment, entry.member_id or None, line)
        if line:
            self.say(line.replace("{side}", side))

    def _tell_reaction(self, entry, data):
        member = entry.member_id
        text = str(data.get("text", "")).replace("{name}", self.name(member, owner=True))
        text = text.replace("{trait}", data.get("trait", "")).replace(
            "{item}", data.get("item", "")
        )
        self.say(self.game.expand_message(text, plain=True))

    def _tell_disobeyed(self, entry, _data):
        name = self.name(entry.member_id)
        if entry.ability_id:
            self.say(self.tr("creature.ignored", "{name} ignored\nyour orders!", name=name))
        else:
            self.say(self.tr("creature.wont_obey", "{name} won't obey!", name=name))

    def _say_refused(self, member, move):
        reason = self.game.ability_unavailable(member, move)
        words = dict(name=self.name(member, owner=True), move=self.move_name(move))
        self.say(self.tr("creature.cant_use", "{name} can't\nuse {move}!", **words))
        if reason:
            self.say(reason)

    def _tell_refused(self, entry, _data):
        words = dict(
            name=self.name(entry.member_id, owner=True), move=self.move_name(entry.ability_id)
        )
        self.say(self.tr("creature.cant_use", "{name} can't\nuse {move}!", **words))

    def _tell_copied(self, entry, data):
        member = entry.member_id
        name = self.name(member, owner=True)
        if data.get("what") == "move":
            move = self.move_name(entry.ability_id)
            self.say(self.tr("creature.copied_move", "{name} learned\n{move}!", name=name,
                             move=move))  # fmt: skip
            return
        game = self.game
        species = game.project.rpg_database.pet_species.get(data.get("species", ""))
        record = game.unit_record(member)
        self.forms.setdefault(
            member,
            {
                "species": record.species_id if record is not None else "",
                "name": self.name(member),
                "maximum": self._max_hp(member),
            },
        )
        self.act("form", member=member)
        words = dict(name=name, species=game.name_of(species, data.get("species", "")))
        self.say(self.tr("creature.copied_form", "{name} took the form\nof {species}!", **words))
        for counter in self.counter_names:  # the stages came with the form
            pool = game.battle.member(member).subject.resources if game.battle else None
            if pool is not None and pool.contains(counter):
                self.counter_seen[(member, counter)] = pool.current(counter)

    def _tell_held_item(self, entry, data):
        game = self.game
        item = game.name_of(game.project.rpg_database.items.get(data.get("item", "")), "")
        words = dict(
            name=self.name(entry.member_id, owner=True),
            target=self.name(entry.target_ids[0], owner=True),
            item=item or data.get("item", ""),
        )
        if data.get("what") == "take":
            line = self.tr("creature.took_item", "{name} took\n{target}'s {item}!", **words)
        elif data.get("what") == "remove":
            line = self.tr(
                "creature.knocked_item", "{name} knocked away\n{target}'s {item}!", **words
            )
        else:
            line = self.tr("creature.swapped_items", "{name} and {target}\nswapped items!",
                           **words)  # fmt: skip
        self.say(line)

    def _tell_driven_off(self, entry, _data):
        name = self.name(entry.member_id, owner=True)
        self.say(self.tr("creature.driven_off", "{name} was\ndriven away!", name=name))

    def _tell_foe_fled(self, entry, _data):
        self._sound("flee")
        name = self.name(entry.member_id, owner=True)
        self.say(self.tr("creature.foe_fled", "{name} fled!", name=name))
        if self.game.battle is not None:
            self.act("gone", side=self._place_key(entry.member_id, "enemies"))

    def _tell_changed_by_move(self, out_member, in_member, data):
        """A move sent its user back, or the one it hit, and another stands there now."""
        side = data.get("side", "heroes")
        key = self._place_key(out_member, side)
        dragged = data.get("dragged")
        if not dragged:
            name = self.name(out_member, owner=True)
            self.say(self.tr("creature.went_back", "{name} went back!", name=name), wait=False)
        self.act("withdraw", side=key, member=out_member)
        if side == "heroes":
            self._swap_order(out_member, in_member)
        self.fallen.discard(in_member)
        kept = data.get("counters") or {}
        for name in self.counter_names:
            self.counter_seen[(in_member, name)] = kept.get(name, 0.0)
        if not dragged and side == "heroes":
            self.say(self._go_line(in_member), wait=False)
        self.act("send_out", side=key, member=in_member, hp=data.get("hp"))
        self.act("box", side=key)
        self.act("mark")
        if dragged:
            name = self.name(in_member, owner=True)
            self.say(self.tr("creature.dragged_out", "{name} was\ndragged out!", name=name))
        elif side == "enemies":
            self.say(
                self.tr(
                    "creature.trainer_sent_out",
                    "{trainer} sent out {name}!",
                    trainer=self.trainer_title() or self.tr("creature.foe", "The foe"),
                    name=self.name(in_member),
                )
            )


__all__ = ["BattleNewsMixin"]
