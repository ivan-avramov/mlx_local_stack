The designer applied the candidate in your copy (it is identical to the designer's own clean copy, checked). Go on with step 3 of your brief.

Your shell already starts in the copy. Your permissions match a command by its first words, so start each command with the program itself: no leading `cd`, no `git -C`, no chains after a `cd`. Allowed first words here: `../impl/.venv/bin/python`, `git diff`, `git status`, `git log`, `git show`, `ls`, `grep`, `rg`, `sed -n`, `cat`, `wc`. If something you need is still refused, do the rest and say so in the report.

The designer's regression run in the third copy has ended: 742 passed, 1 xfailed; `test_native_retention_capacity.py` 9 passed.
