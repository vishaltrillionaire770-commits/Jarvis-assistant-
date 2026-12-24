from jarvis.tools.files import FileManagerTool


def test_create_and_read_file(tmp_path):
    tool = FileManagerTool()
    f = tmp_path / "note.txt"
    r = tool.execute(action="create_file", path=str(f), content="hello world")
    assert r.ok
    r2 = tool.execute(action="read_text", path=str(f))
    assert r2.ok and r2.output == "hello world"


def test_create_folder_list_dir(tmp_path):
    tool = FileManagerTool()
    r = tool.execute(action="create_folder", path=str(tmp_path / "sub"))
    assert r.ok
    r2 = tool.execute(action="list_dir", path=str(tmp_path))
    assert "sub" in r2.output


def test_copy_and_move(tmp_path):
    tool = FileManagerTool()
    src = tmp_path / "a.txt"
    src.write_text("x")
    tool.execute(action="copy", path=str(src), dest=str(tmp_path / "b.txt"))
    assert (tmp_path / "b.txt").read_text() == "x"
    tool.execute(action="move", path=str(tmp_path / "b.txt"), dest=str(tmp_path / "c.txt"))
    assert not (tmp_path / "b.txt").exists()
    assert (tmp_path / "c.txt").exists()


def test_delete_requires_confirmation(tmp_path):
    tool = FileManagerTool()
    f = tmp_path / "doomed.txt"
    f.write_text("bye")
    r = tool.execute(action="delete", path=str(f))
    assert not r.ok
    assert "confirmed" in r.error
    assert f.exists()

    r2 = tool.execute(action="delete", path=str(f), confirmed=True)
    assert r2.ok
    assert not f.exists()


def test_search_pattern(tmp_path):
    tool = FileManagerTool()
    (tmp_path / "a.log").write_text("1")
    (tmp_path / "b.txt").write_text("2")
    r = tool.execute(action="search", path=str(tmp_path), pattern="*.log")
    assert r.ok
    assert len(r.output) == 1 and r.output[0].endswith("a.log")


def test_zip_and_unzip(tmp_path):
    tool = FileManagerTool()
    src = tmp_path / "f.txt"
    src.write_text("zipped")
    archive = tmp_path / "out.zip"
    r = tool.execute(action="zip", path=str(src), dest=str(archive))
    assert r.ok and archive.exists()
    extract_dir = tmp_path / "extracted"
    r2 = tool.execute(action="unzip", path=str(archive), dest=str(extract_dir))
    assert r2.ok
    assert (extract_dir / "f.txt").read_text() == "zipped"


def test_unknown_action_reports_error(tmp_path):
    tool = FileManagerTool()
    r = tool.execute(action="levitate", path=str(tmp_path))
    assert not r.ok and "Unknown action" in r.error


def test_tool_never_crashes_on_missing_path(tmp_path):
    tool = FileManagerTool()
    r = tool.execute(action="read_text", path=str(tmp_path / "does_not_exist.txt"))
    assert not r.ok
    assert r.error is not None
