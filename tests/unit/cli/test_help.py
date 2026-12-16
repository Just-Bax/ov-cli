from __future__ import annotations


def test_the_root_help_lists_every_command_in_a_section(capsys):
    from ov.cli.commands import BUILTIN_NAMES
    from ov.cli.help import SECTIONS
    from ov.cli.main import build_parser

    listed = {name for _, names in SECTIONS for name in names}
    assert BUILTIN_NAMES - {"ui"} <= listed

    build_parser([]).print_help()
    shown = capsys.readouterr().out
    assert "Usage  ov [-i INSTANCE] <command> [options]" in shown
    for name in listed:
        assert f"  {name} " in shown


def test_the_old_allow_plsql_flag_is_accepted_and_hidden(capsys):
    from ov.cli.main import build_parser

    argv = ["agent", "--full-access", "--allow-plsql"]
    args = build_parser(argv).parse_args(argv)
    assert args.full_access is True

    commands = next(a for a in build_parser(["agent"])._actions if getattr(a, "choices", None))
    commands.choices["agent"].print_help()
    assert "allow-plsql" not in capsys.readouterr().out
