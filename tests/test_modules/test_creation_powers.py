import asyncio

from classes.characters import Controls, PowerStep
from classes.characters.Card import Card
from classes.combat import Abilities
from classes.combat.AbilityFlow import AbilityFlow
from classes.combat.Loadout import Loadout
from classes.economy.Enchanting import spellcaster
from classes.kernel.ConfigData import ConfigData
from database.transactions.AbilityTransactions import APPROVED, AbilityTransactions, PASSIVE, PENDING
from database.transactions.CharacterTransactions import CharacterTransactions
from database.transactions.DraftTransactions import DraftTransactions
from resources.configs.ConfigMapping import ConfigMapping
from test_modules.base import DatabaseTestCase, GUILD_ID, USER_ID
from test_modules.test_interview import InterviewTestCase


def make(name: str, school=None, kind: str = Abilities.ABILITY, tier: str = Abilities.WEAK, state: str = APPROVED,
         passive: bool = False) :
	"""An ability, or a spell of the school."""
	if school is not None :
		kind = Abilities.SPELL
	effects = [] if passive else [{"key" : "bolt" if kind == Abilities.SPELL else "strike"}]
	return AbilityTransactions().add(GUILD_ID, name, kind=kind, tier=tier, effects=effects,
	                                 stat=school.casting_stat if school else "strength", damage_type="Blunt",
	                                 school_id=school.id if school else None, state=state,
	                                 activation=PASSIVE if passive else "active")


def draft() :
	return DraftTransactions().get(USER_ID)


class PowersTestCase(InterviewTestCase) :
	"""The interview server, with the standard schools, two spells in the first and one ability."""

	def setUp(self) :
		super().setUp()
		AbilityFlow.ensure_schools(GUILD_ID)
		self.schools = AbilityFlow.schools(GUILD_ID)
		self.school = self.schools[0]
		self.spark = make("Spark", self.school, tier=Abilities.CANTRIP)
		self.flare = make("Flare", self.school, tier=Abilities.STRONG)
		self.smash = make("Smash")

	def to_powers(self) :
		"""Starts an interview and answers up to the abilities-or-magic step."""
		self.start()
		self.answer_all("Aria", "Aria: text", "30", "skip", "skip", "buy", "5 5 5 5 6 6 6")
		self.assertEqual(self.step(), PowerStep.STEP)


class TestQueue(InterviewTestCase) :

	def test_asked_only_once_something_is_approved(self) :
		draft_, _ = self.start()
		self.assertNotIn(PowerStep.STEP, draft_.answers["queue"])
		DraftTransactions().delete(USER_ID)
		AbilityFlow.ensure_schools(GUILD_ID)
		make("Pending", state=PENDING)
		self.assertNotIn(PowerStep.STEP, self.start()[0].answers["queue"])
		DraftTransactions().delete(USER_ID)
		make("Smash")
		queue = self.start()[0].answers["queue"]
		self.assertEqual(queue[-3 :], ["stats", PowerStep.STEP, "summary"])


class TestPaths(PowersTestCase) :

	def test_the_question_offers_three_paths(self) :
		self.to_powers()
		text = PowerStep.prompt(draft())
		for word in ("**abilities**", "**spells**", "**schools**", "**skip**") :
			self.assertIn(word, text)
		self.assertIn("Please pick a path first", self.say("Spark").text)

	def test_skip_moves_on_with_nothing(self) :
		self.to_powers()
		reply = self.say("skip")
		self.assertIn("**Summary**", reply.text)
		self.assertIn("Abilities & magic:** none yet", reply.text)

	def test_school_path_can_be_turned_off(self) :
		ConfigData().add_key(GUILD_ID, ConfigMapping.SCHOOL_LIMIT, 0, overwrite=True)
		self.to_powers()
		self.assertNotIn("**schools**", PowerStep.prompt(draft()))
		self.assertIn("doesn't use the school path", self.say("schools").text)

	def test_changing_path_clears_the_picks(self) :
		self.to_powers()
		self.say("spells")
		self.say("Spark")
		self.assertEqual(draft().answers["powers"], [self.spark.id])
		self.say("path")
		self.assertIsNone(draft().answers["power_path"])
		self.say("abilities")
		self.assertEqual(draft().answers["powers"], [])


class TestSpells(PowersTestCase) :

	def test_spells_are_picked_within_their_slots(self) :
		self.to_powers()
		text = self.say("spells").text
		self.assertIn("Pick Aria's spells", text)
		self.assertIn("Spark (Cantrip spell)", text)
		# Abilities aren't offered on the spell path.
		self.assertNotIn("Smash", text)
		reply = self.say("Spark, Flare")
		self.assertIn("Added Spark, Flare", reply.text)
		self.assertIn("Cantrip 1/1", reply.text)
		self.assertIn("Spellcasters know at most", self.say(make("Ember", self.school, tier=Abilities.CANTRIP).name).text)
		self.assertIn("Took out Spark", self.say("remove Spark").text)
		self.assertIn("Added Ember", self.say("Ember").text)
		self.assertIn("isn't one of the options", self.say("Smash").text)

		reply = self.say("done")
		self.assertIn("Spells: Flare, Ember", reply.text)
		reply = self.say("submit")
		self.assertTrue(reply.finished)
		character = CharacterTransactions().get(USER_ID, GUILD_ID, "aria")
		self.assertEqual([ability.name for _, ability in AbilityTransactions().known(character.id)], ["Flare", "Ember"])

	def test_picks_that_stopped_being_approved_drop_out(self) :
		self.to_powers()
		self.answer_all("spells", "Spark", "done")
		AbilityTransactions().update(self.spark.id, state=PENDING)
		self.assertEqual(PowerStep.summary(draft()), "Spells: none picked")

	def test_picks_that_no_longer_fit_are_reported_at_submit(self) :
		self.to_powers()
		self.answer_all("schools", "1", "done")
		ConfigData().add_key(GUILD_ID, ConfigMapping.SCHOOL_LIMIT, 0, overwrite=True)
		reply = self.say("submit")
		self.assertTrue(reply.finished)
		self.assertIn("Not all of your abilities or magic could be learned", reply.text)
		self.assertEqual(AbilityFlow.taken_schools(reply.character.id), [])


class TestAbilities(PowersTestCase) :

	def test_ability_slots_and_passives(self) :
		self.to_powers()
		guard = make("Guard", passive=True)
		self.say("abilities")
		self.assertIn("Slots used: 2/3", self.say("Guard").text)
		self.assertIn("Added Smash", self.say("Smash").text)
		self.assertIn("ability slots", self.say(make("Kick").name).text)
		self.answer_all("done", "submit")
		character = CharacterTransactions().get(USER_ID, GUILD_ID, "aria")
		self.assertEqual({ability.id for _, ability in AbilityTransactions().known(character.id)},
		                 {guard.id, self.smash.id})


class TestSchools(PowersTestCase) :

	def test_a_whole_school(self) :
		self.to_powers()
		text = self.say("schools").text
		self.assertIn(f"{self.school.name} ({self.school.casting_stat.capitalize()}, 2 spells)", text)
		self.assertIn("Schools taken: 0/1", text)
		self.say(self.school.name)
		self.assertIn("at most 1 school", self.say(self.schools[1].name).text)
		self.assertIn(f"Schools: {self.school.name}", self.say("done").text)
		self.say("submit")

		character = CharacterTransactions().get(USER_ID, GUILD_ID, "aria")
		self.assertEqual([school.id for school in AbilityFlow.taken_schools(character.id)], [self.school.id])
		self.assertEqual(AbilityTransactions().known(character.id), [])
		self.assertTrue(spellcaster(character.id))
		self.assertIn(f"School: {self.school.name} (2 spells)", Card.abilities_text(character))

	def test_the_limit_follows_the_setting(self) :
		ConfigData().add_key(GUILD_ID, ConfigMapping.SCHOOL_LIMIT, 2, overwrite=True)
		self.to_powers()
		self.say("schools")
		self.assertIn("Added", self.say(f"1, 2").text)
		self.assertIn("at most 2 schools", self.say("3").text)


class TestSchoolRules(DatabaseTestCase) :

	def setUp(self) :
		super().setUp()
		self.add_server()
		AbilityFlow.ensure_schools(GUILD_ID)
		self.school = AbilityFlow.schools(GUILD_ID)[0]
		self.spark = make("Spark", self.school)
		self.character = self.add_character()

	def test_school_spells_reach_fights_and_grow(self) :
		make("Ward", self.school, passive=True)
		make("Draft", self.school, state=PENDING)
		AbilityTransactions().take_school(self.character.id, self.school.id)
		self.assertEqual([ability["name"] for ability in Loadout.abilities(self.character.id)], ["Spark"])
		make("Later", self.school)
		self.assertEqual([ability["name"] for ability in Loadout.abilities(self.character.id)], ["Later", "Spark"])

	def test_the_school_path_learns_nothing_one_by_one(self) :
		AbilityTransactions().take_school(self.character.id, self.school.id)
		self.assertIn("through its school", AbilityFlow.learn_problem(self.character, self.spark, None))
		other = make("Other", AbilityFlow.schools(GUILD_ID)[1])
		self.assertIn("casts from whole schools", AbilityFlow.learn_problem(self.character, other, None))
		self.assertIn("casts from whole schools", AbilityFlow.learn_problem(self.character, make("Smash"), None))

	def test_event_schools_and_abilities_dont_count(self) :
		AbilityTransactions().take_school(self.character.id, self.school.id, event=True, granted_by=USER_ID)
		self.assertIsNone(AbilityFlow.learn_problem(self.character, make("Smash"), None))
		AbilityTransactions().leave_school(self.character.id, self.school.id)
		AbilityTransactions().learn(self.character.id, self.spark.id, event=True, granted_by=USER_ID)
		self.assertIsNone(AbilityFlow.school_problem(self.character, self.school))

	def test_gm_granted_schools(self) :
		"""/gm school grant: an event school skips the limit and counts even before the school is approved."""
		AbilityTransactions().take_school(self.character.id, self.school.id)
		hexes = AbilityTransactions().add_school(GUILD_ID, "Hexes", casting_stat="charisma", state=PENDING)
		make("Curse", hexes)
		self.assertIn("at most 1", AbilityFlow.school_problem(self.character, AbilityFlow.schools(GUILD_ID)[1]))
		AbilityTransactions().take_school(self.character.id, hexes.id, event=True, granted_by=USER_ID)
		self.assertEqual(sorted(spell.name for spell in AbilityFlow.school_spells(self.character.id)),
		                 ["Curse", "Spark"])
		self.assertTrue(spellcaster(self.character.id))
		self.assertIn("School: Hexes (1 spell · event)", Card.abilities_text(self.character))

	def test_taking_a_school_needs_no_single_picks(self) :
		AbilityTransactions().learn(self.character.id, self.spark.id)
		self.assertIn("Forget them first", AbilityFlow.school_problem(self.character, self.school))
		AbilityTransactions().forget(self.character.id, self.spark.id)
		self.assertIsNone(AbilityFlow.school_problem(self.character, self.school))
		pending = AbilityTransactions().add_school(GUILD_ID, "Hexes", casting_stat="charisma", state=PENDING)
		self.assertIn("not been approved", AbilityFlow.school_problem(self.character, pending))
		ConfigData().add_key(GUILD_ID, ConfigMapping.SCHOOL_LIMIT, 0, overwrite=True)
		self.assertIn("doesn't use the school path", AbilityFlow.school_problem(self.character, self.school))


class TestPowerControls(PowersTestCase) :

	def press(self, action=None, menu=None, value=None) :
		current = draft()
		resolved = Controls.resolve(current, current.kind, current.step, action, menu, value)
		return resolved[0] if resolved else None

	def test_menus_and_buttons(self) :
		self.to_powers()
		controls = Controls.build(draft())
		self.assertEqual([option.value for option in controls.menus[0].options], ["abilities", "spells", "schools"])
		self.assertIn("skip", [button.action for button in controls.buttons])
		self.say(self.press(menu="pick", value="spells"))
		controls = Controls.build(draft())
		self.assertEqual([button.action for button in controls.buttons], ["done", "path", "back", "cancel"])
		typed = self.press(menu="add", value=f"#{self.flare.id}")
		self.assertIn("Added Flare", self.say(typed).text)
		self.assertEqual(self.press(menu="remove", value=f"#{self.flare.id}"), "remove 1")
		self.assertIn("Took out Flare", self.say("remove 1").text)

	def test_view_fits_discord(self) :
		from views.buttons import InterviewControls

		self.to_powers()

		async def build() :
			return InterviewControls.view(draft())

		payload = asyncio.run(build()).to_components()
		self.assertLessEqual(len(payload), 5)
		self.assertTrue(all(len(row["components"]) <= 5 for row in payload))


class TestAbilityPaging(DatabaseTestCase) :

	def test_more_abilities_than_a_menu_holds(self) :
		from views.combat.ActionPanel import ActionPanel, NEXT_PAGE, PAGE_SIZE, PREVIOUS_PAGE

		abilities = [{"id" : number, "name" : f"Spell {number}"} for number in range(40)]

		async def page() :
			panel = ActionPanel(USER_ID, 1, 1)
			first, turns = panel._ability_page(abilities)
			self.assertEqual((len(first), [turn.value for turn in turns]), (PAGE_SIZE, [NEXT_PAGE]))
			panel.ability_page = 1
			second, turns = panel._ability_page(abilities)
			self.assertEqual((second[0]["id"], [turn.value for turn in turns]), (PAGE_SIZE, [PREVIOUS_PAGE]))
			self.assertEqual(panel._ability_page(abilities[:25])[1], [])

		asyncio.run(page())
