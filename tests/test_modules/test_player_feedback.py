"""Player feedback of December 2026: seeing the stats when spending level-up points, and seeing who plays whom."""
from classes.characters.Card import Card
from classes.characters.Roster import Roster
from classes.characters.Special import Special
from classes.proxy.Proxy import Proxy
from database.transactions.CharacterTransactions import CharacterTransactions, DEAD, DENIED, PENDING, RETIRED
from test_modules.base import DatabaseTestCase, GUILD_ID, USER_ID

OTHER_USER = 288647277181665281


class TestSpendingShowsTheStats(DatabaseTestCase) :

	def setUp(self) :
		super().setUp()
		self.add_server()

	def test_each_stat_shows_its_value_and_cap(self) :
		character = self.add_character(strength=10, luck=3)
		lines = Special.spend_lines(character)
		self.assertEqual(len(lines), 7)
		self.assertEqual(lines[0], "Strength 10 / 10 (full)")
		self.assertEqual(lines[-1], "Luck 3 / 10")

	def test_legendary_characters_have_doubled_caps(self) :
		character = self.add_character(legendary=True)
		self.assertEqual(set(Special.maximums(character).values()), {20})
		self.assertEqual(Special.spend(CharacterTransactions().update(character.id, unspent_points=6), "strength",
		                               6)[0].strength, 11)

	def test_the_level_up_announcement_lists_the_stats(self) :
		character = CharacterTransactions().update(self.add_character(agility=8).id, level=2, unspent_points=1)
		text = Proxy.level_text(character)
		self.assertIn("reached level 2", text)
		self.assertIn("1 unspent SPECIAL point;", text)
		self.assertIn("Strength 5 · Perception 5", text)
		self.assertIn("Agility 8", text)


class TestWhoPlaysWhom(DatabaseTestCase) :

	def setUp(self) :
		super().setUp()
		self.add_server()

	def test_the_card_names_the_player(self) :
		embed = Card.embeds(self.add_character())[0]
		self.assertIn(("Player", f"<@{USER_ID}>"), [(field.name, field.value) for field in embed.fields])

	def test_the_roster_lists_posted_characters_by_name(self) :
		self.add_character("zed")
		self.add_character("Ayla", user_id=OTHER_USER)
		self.add_character("Mira", state=RETIRED)
		self.add_character("Bram", state=DEAD)
		self.add_character("Waiting", state=PENDING)
		self.add_character("Refused", state=DENIED)
		self.add_character("Elsewhere", guild_id=GUILD_ID + 1)
		names = [character.name for character in Roster.characters(GUILD_ID)]
		self.assertEqual(names, ["Ayla", "Bram", "Mira", "zed"])
		self.assertEqual([c.name for c in Roster.characters(GUILD_ID, OTHER_USER)], ["Ayla"])

	def test_a_line_names_the_player_and_level(self) :
		character = CharacterTransactions().update(self.add_character().id, level=4)
		self.assertEqual(Roster.line(character, present=True), f"**Ayla** | <@{USER_ID}> | level 4")
		retired = self.add_character("Mira", state=RETIRED)
		self.assertEqual(Roster.line(retired, present=False),
		                 f"**Mira** | <@{USER_ID}> | level 1 | retired | player left the server (id {USER_ID})")

	def test_left_only_keeps_the_players_who_left(self) :
		self.add_character("Ayla")
		self.add_character("Bram", user_id=OTHER_USER)
		characters = Roster.characters(GUILD_ID)
		here = lambda uid : uid == USER_ID
		self.assertEqual(len(Roster.lines(characters, here)), 2)
		lines = Roster.lines(characters, here, left_only=True)
		self.assertEqual(len(lines), 1)
		self.assertIn("**Bram**", lines[0])
		self.assertIn("player left the server", lines[0])
