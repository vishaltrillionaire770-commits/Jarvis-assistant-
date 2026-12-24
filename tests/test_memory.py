from jarvis.memory import MemoryStore


def test_remember_and_recall(tmp_data_dir):
    store = MemoryStore(tmp_data_dir / "mem.db")
    store.remember("preference", "dark mode", key="theme")
    results = store.recall(kind="preference")
    assert len(results) == 1
    assert results[0].value == "dark mode"


def test_remember_updates_same_key(tmp_data_dir):
    store = MemoryStore(tmp_data_dir / "mem.db")
    m1 = store.remember("preference", "light mode", key="theme")
    m2 = store.remember("preference", "dark mode", key="theme")
    assert m1.id == m2.id
    assert store.recall(kind="preference")[0].value == "dark mode"


def test_correct_memory(tmp_data_dir):
    store = MemoryStore(tmp_data_dir / "mem.db")
    m = store.remember("fact", "old value")
    assert store.correct(m.id, "new value") is True
    assert store.get(m.id).value == "new value"


def test_forget_and_forget_all(tmp_data_dir):
    store = MemoryStore(tmp_data_dir / "mem.db")
    m1 = store.remember("fact", "a")
    store.remember("fact", "b")
    assert store.forget(m1.id) is True
    assert store.forget(m1.id) is False  # already gone
    assert len(store.recall(kind="fact")) == 1
    deleted = store.forget_all(kind="fact")
    assert deleted == 1
    assert store.recall() == []


def test_stores_complex_values(tmp_data_dir):
    store = MemoryStore(tmp_data_dir / "mem.db")
    store.remember("past_task", {"command": "open chrome", "ok": True})
    recalled = store.recall(kind="past_task")[0]
    assert recalled.value == {"command": "open chrome", "ok": True}
