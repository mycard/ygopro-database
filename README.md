Some databases of ygopro.

They are for now just for test.

New cards in ja-JP and en-US, once zh-CN has them:

```
python update.py
```

It adds the cards they lack, with the texts of Konami's card database, or, in English, Yugipedia's for a card that is not
released in English. What is there stays as it is. Look at what it lists as left out. The top of `update.py` has the rules and
the other options. Python 3.11 or newer; `python -m unittest` runs the tests, and checks the text of every Pendulum Monster.