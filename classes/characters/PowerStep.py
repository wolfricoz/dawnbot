"""The interview step where a new character picks its abilities or magic.

A character takes one path (a GM can still grant more as events):
  abilities   abilities (physical effects) picked into its ability slots
  spells      spells picked one by one into its spell slots
  schools     whole magic schools (up to SCHOOL_LIMIT); it knows every approved active spell in them, including spells
              approved later, and learns nothing one by one
  none        decides later, with /ability learn or /school take

Only approved abilities, spells and schools can be picked here; new ones are built with /ability create once the
character is approved. The picks wait in the draft (answers["power_path"], answers["powers"] for ability ids and
answers["schools"] for school ids) and are learned when the character is submitted, each going through the usual
checks again (see apply). Like Interview, this module never talks to Discord.
"""
from types import SimpleNamespace

from classes.characters.Access import Access
from classes.characters.Special import STATS, Special
from classes.combat import Abilities as AbilityRules
from classes.combat.Effects import CANTRIP, NORMAL, STRONG, WEAK
from database.database import Characters, Drafts
from database.transactions.AbilityTransactions import APPROVED, AbilityTransactions, PASSIVE

STEP = "powers"
ABILITIES = "abilities"
SPELLS = "spells"
SCHOOLS = "schools"
NONE = "none"
# What the player can type to pick a path.
PATH_WORDS = {"abilities" : ABILITIES, "ability" : ABILITIES, "spells" : SPELLS, "spell" : SPELLS,
              "schools" : SCHOOLS, "school" : SCHOOLS}
CHANGE_PATH = ("path", "change path")
# How much of a prompt the list of options may take; Discord messages hold 2000 characters.
LIST_BUDGET = 1100


# ============================================================
def _flow() :
	# AbilityFlow imports CharacterFlow, which imports the interview, so it is loaded when needed.
	from classes.combat.AbilityFlow import AbilityFlow

	return AbilityFlow


# ============================================================
def paths(guild_id: int) -> list[str] :
	"""The paths a new character can take on this server."""
	return [ABILITIES, SPELLS] + ([SCHOOLS] if _flow().school_limit(guild_id) > 0 else [])


# ============================================================
def available(guild_id: int) -> bool :
	"""Whether the interview asks this step: the server has an approved ability or spell. Every server has the
	standard schools, but until spells exist there is nothing worth picking."""
	return bool(AbilityTransactions().get_all(guild_id, states=[APPROVED]))


# ============================================================
def path(draft: Drafts) -> str | None :
	return draft.answers.get("power_path")


# ============================================================
def options(draft: Drafts) -> list :
	"""What the draft's path can pick: approved abilities or spells the member isn't locked out of, or approved
	schools."""
	chosen_path = path(draft)
	if chosen_path == SCHOOLS :
		return _flow().schools(draft.guild_id)
	if chosen_path not in (ABILITIES, SPELLS) :
		return []
	kind = AbilityRules.ABILITY if chosen_path == ABILITIES else AbilityRules.SPELL
	access = Access.from_dict(draft.answers.get("access")).for_character(None)
	found = []
	for ability in AbilityTransactions().get_all(draft.guild_id, states=[APPROVED]) :
		if ability.kind != kind :
			continue
		if ability.tag_ids and access.check(_flow().requirements(ability)) :
			continue
		found.append(ability)
	return found


# ============================================================
def chosen(draft: Drafts) -> list :
	"""The picks that can still be picked, in the order they were picked."""
	key = "schools" if path(draft) == SCHOOLS else "powers"
	by_id = {option.id : option for option in options(draft)}
	return [by_id[item_id] for item_id in draft.answers.get(key) or [] if item_id in by_id]


# ============================================================
def _stand_in(draft: Drafts) -> SimpleNamespace :
	"""The character as the draft has it so far, for the AP check (AbilityFlow.ap_problem)."""
	base = Special.rules(draft.guild_id).base
	stats = draft.answers.get("stats") or {}
	return SimpleNamespace(name=draft.answers.get("name") or "Your character", guild_id=draft.guild_id,
	                       legendary=False, **{stat : stats.get(stat, base) for stat in STATS})


# ============================================================
def add_problem(draft: Drafts, item, picked: list) -> str | None :
	"""Why item can't join the picks, or None."""
	if any(other.id == item.id for other in picked) :
		return f"{item.name} is already picked."
	if path(draft) == SCHOOLS :
		return AbilityRules.check_school([], [school.name for school in picked], item.name,
		                                 _flow().school_limit(draft.guild_id))
	known = [(other.kind, other.tier, False, other.activation == PASSIVE) for other in picked]
	problem = AbilityRules.check_learn(known, item.kind, item.tier, False, item.activation == PASSIVE)
	return problem or _flow().ap_problem(_stand_in(draft), item, picked)


# ============================================================
def label(item) -> str :
	"""An option as the lists show it, like `Firebolt (Weak spell)` or `Elementalism (Intelligence, 12 spells)`."""
	if hasattr(item, "casting_stat") :
		count = len(AbilityTransactions().school_spells([item.id]))
		return f"{item.name} ({item.casting_stat.capitalize()}, {count} spell{'s' if count != 1 else ''})"
	kind = "passive" if item.activation == PASSIVE else item.kind
	return f"{item.name} ({item.tier.capitalize()} {kind})"


# ============================================================
def _slots_text(draft: Drafts, picked: list) -> str :
	if path(draft) == SCHOOLS :
		limit = _flow().school_limit(draft.guild_id)
		return f"Schools taken: {len(picked)}/{limit}."
	if path(draft) == SPELLS :
		used = {tier : len([spell for spell in picked if spell.tier == tier]) for tier in AbilityRules.SPELL_SLOTS}
		return "Slots used: " + ", ".join(f"{tier.capitalize()} {used[tier]}/{limit}"
		                                  for tier, limit in AbilityRules.SPELL_SLOTS.items()) + "."
	used = sum(AbilityRules.slots(ability.activation == PASSIVE) for ability in picked)
	return f"Slots used: {used}/{AbilityRules.ABILITY_SLOTS}."


# ============================================================
def prompt(draft: Drafts) -> str :
	name = draft.answers.get("name") or "your character"
	chosen_path = path(draft)
	if chosen_path not in (ABILITIES, SPELLS, SCHOOLS) :
		limit = _flow().school_limit(draft.guild_id)
		lines = [f"**Does {name} use abilities or magic?**",
		         "A character takes one path (a GM can still grant more later):",
		         f"- **abilities**: physical techniques. {AbilityRules.ABILITY_SLOTS} ability slots: an active ability "
		         f"takes 1, a passive {AbilityRules.PASSIVE_SLOTS}, and at most {AbilityRules.ABILITY_STRONG_SLOTS} "
		         f"can be Strong.",
		         f"- **spells**: pick spells one by one: {AbilityRules.SPELL_SLOTS[CANTRIP]} Cantrip, "
		         f"{AbilityRules.SPELL_SLOTS[WEAK]} Weak, {AbilityRules.SPELL_SLOTS[NORMAL]} Normal and "
		         f"{AbilityRules.SPELL_SLOTS[STRONG]} Strong."]
		if SCHOOLS in paths(draft.guild_id) :
			lines.append(f"- **schools**: take {'a whole school' if limit == 1 else f'up to {limit} whole schools'} "
			             f"and know every approved spell in {'it' if limit == 1 else 'them'}, including new ones as "
			             f"they are approved. Far more spells, but no single spells or abilities on top.")
		words = ", ".join(f"**{each}**" for each in paths(draft.guild_id))
		lines.append(f"Type {words}, or **skip** to decide later (/ability learn"
		             f"{', /school take' if SCHOOLS in paths(draft.guild_id) else ''}).")
		return "\n".join(lines)

	picked = chosen(draft)
	available_options = options(draft)
	title = {ABILITIES : f"**Pick {name}'s abilities.**", SPELLS : f"**Pick {name}'s spells.**",
	         SCHOOLS : f"**Pick {name}'s school{'s' if _flow().school_limit(draft.guild_id) != 1 else ''}.**"}
	lines = [title[chosen_path], _slots_text(draft, picked)]
	if not available_options :
		lines.append("There is nothing approved to pick yet. Type **done** and build your own with /ability create "
		             "once your character is approved, or **path** to choose another path.")
		return "\n".join(lines)
	listed, used = [], 0
	for number, option in enumerate(available_options, start=1) :
		line = f"{number}. {label(option)}"
		if used + len(line) > LIST_BUDGET :
			listed.append(f"…and {len(available_options) - number + 1} more; type a name to pick one of those.")
			break
		listed.append(line)
		used += len(line) + 1
	lines += listed
	if picked :
		lines.append(f"**Picked:** {', '.join(option.name for option in picked)}")
	lines.append("Type numbers or names (separated by commas) to add them, **remove** and a name to take one out, "
	             "**done** when you're finished, or **path** to choose another path.")
	return "\n".join(lines)


# ============================================================
def summary(draft: Drafts) -> str :
	chosen_path = path(draft)
	picked = chosen(draft)
	if chosen_path not in (ABILITIES, SPELLS, SCHOOLS) :
		return "none yet (learn them later with /ability learn)"
	heading = {ABILITIES : "Abilities", SPELLS : "Spells", SCHOOLS : "Schools"}[chosen_path]
	return f"{heading}: {', '.join(option.name for option in picked) or 'none picked'}"


# ============================================================
def _pick(items: list, text: str) :
	if text.isdigit() and 1 <= int(text) <= len(items) :
		return items[int(text) - 1]
	return next((item for item in items if item.name.lower() == text.lower()), None)


# ============================================================
def answer(draft: Drafts, text: str, command: str) -> tuple[str | None, bool] :
	"""Handles a message at this step: (what to tell the player before the prompt, or None; whether to move on).
	Picks are saved in the draft's answers; the caller saves the draft."""
	answers = draft.answers
	chosen_path = path(draft)
	if command in ("skip", NONE) :
		answers.update(power_path=NONE, powers=[], schools=[])
		return None, True
	if command in PATH_WORDS :
		new_path = PATH_WORDS[command]
		if new_path not in paths(draft.guild_id) :
			return "This server doesn't use the school path.", False
		if new_path != chosen_path :
			answers.update(power_path=new_path, powers=[], schools=[])
		return None, False
	if command in CHANGE_PATH :
		answers.update(power_path=None, powers=[], schools=[])
		return None, False
	if chosen_path not in (ABILITIES, SPELLS, SCHOOLS) :
		words = ", ".join(f"**{each}**" for each in paths(draft.guild_id))
		return f"Please pick a path first: {words}, or **skip**.", False
	if command == "done" :
		return None, True

	key = "schools" if chosen_path == SCHOOLS else "powers"
	picked = chosen(draft)
	if command.startswith("remove") :
		target = text[len("remove") :].strip()
		item = _pick(picked, target)
		if item is None :
			return f"{target or 'That'} isn't one of your picks.", False
		answers[key] = [other.id for other in picked if other.id != item.id]
		return f"Took out {item.name}.", False

	available_options = options(draft)
	added, problem = [], None
	for part in [piece.strip() for piece in text.split(",") if piece.strip()] :
		item = _pick(available_options, part)
		if item is None :
			problem = f"{part} isn't one of the options. Use the numbers or names from the list."
			break
		problem = add_problem(draft, item, picked)
		if problem :
			break
		picked.append(item)
		added.append(item.name)
	answers[key] = [item.id for item in picked]
	note = f"Added {', '.join(added)}. " if added else ""
	return (note + (problem or "")).strip() or None, False


# ============================================================
def apply(draft: Drafts, character: Characters) -> list[str] :
	"""Learns the picks for a newly saved character, each checked again, since things can change while a draft waits.

	@return: a sentence for each pick that couldn't be learned.
	"""
	flow = _flow()
	access = Access.from_dict(draft.answers.get("access"))
	transactions = AbilityTransactions()
	problems = []
	for item in chosen(draft) :
		if path(draft) == SCHOOLS :
			problem = flow.school_problem(character, item)
			if problem is None :
				transactions.take_school(character.id, item.id)
		else :
			problem = flow.learn_problem(character, item, access)
			if problem is None :
				transactions.learn(character.id, item.id)
		if problem :
			problems.append(problem)
	return problems
