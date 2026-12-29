---
checked:
paths:
  - "<folder>/**"
---

# <rule topic>

- <one rule: what always happens here and why>

## How it works now

- <what the code does today, 5–10 lines; the item that changes the behavior edits it>

<!-- checked: is the day the rule was checked against the files in paths: (YYYY-MM-DD). Fill it in
     once the rule is written; after that mast merge sets the date, and mast status names a rule
     that fell behind.

     A protected path is the same kind of rule, only it forbids:

       paths: ["migrations/**"]
       "Migrations are applied in production. Never edit existing files — add new
        ones. Need to change an applied migration — ask a human."

     Access itself is not restricted, and cannot be: the agent reads anything it
     likes. The rule simply lands in its context at the moment it reaches for
     those files. The immunity boundary is text, not a mechanism. -->
