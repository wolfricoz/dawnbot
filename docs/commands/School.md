---
layout: default
title: School
parent: Commands
nav_order: 35
---

<h1>School</h1>
<h6>version: 1.0: Restructure</h6>
<h6>Documentation automatically generated from docstrings.</h6>

Magic schools that spells belong to.


### `create`

**Usage:** `/school create <name> <casting_stat> <description>`

> Proposes a magic school. Spells of a school use its casting stat (Intelligence or Charisma) for their rolls.
> Staff review it before spells can use it. Every server also has the standard schools (see /school list).

---

### `edit`

**Usage:** `/school edit <name> <new_name> <casting_stat> <description>`

> Changes a magic school you proposed (staff can change any, including the standard ones). A member's change
> sends the school back to staff for review. Changing the casting stat changes it for every spell of the
> school too.

---

### `list`

**Usage:** `/school list`

> Lists the server's magic schools and their casting stats.

---

### `view`

**Usage:** `/school view <name>`

> Shows a magic school and the approved spells that belong to it.

---

### `take`

**Usage:** `/school take <character> <school>`

> Puts your character on the school path: it knows every approved active spell of the school, including spells
> approved later, instead of picking spells one by one. A character can take up to SCHOOL_LIMIT schools (1 by
> default) and can't learn single spells or abilities on top (a GM can still grant them as events), so one that
> learned any must forget them first.

---

### `leave`

**Usage:** `/school leave <character> <school>`

> Takes your character off a school it took, with all of that school's spells. Once it has no schools left it
> can learn spells or abilities one by one again. Schools granted by an event can only be taken away by a GM
> (/gm school take).

---

