"""
Engine C CLI — render-outcome command
Usage: python -m engine_c.cli render-outcome [--template PATH] [--output PATH]
"""
import argparse
import sys
from pathlib import Path


def cmd_render_outcome(args):
    from engine_c.renderer import render_outcome
    out_path, char_count = render_outcome(
        template_path=args.template or None,
        output_path=args.output or None,
    )
    print(f"[✓] outcome_sample_full.md written → {out_path}")
    print(f"    Size: {char_count:,} characters")
    # Verify proxy disclaimer present
    with open(out_path, encoding="utf-8") as f:
        content = f.read()
    if "LogiHub Engine v1.0" in content and "proxy" in content.lower():
        print("[✓] Proxy disclaimer: PRESENT")
    else:
        print("[✗] WARNING: Proxy disclaimer NOT found — check template Section 0")
    # Verify minimum length
    if char_count >= 10000:
        print(f"[✓] Length check: {char_count:,} chars ≥ 10,000")
    else:
        print(f"[✗] WARNING: Output too short ({char_count:,} chars < 10,000)")
    return 0


def main():
    parser = argparse.ArgumentParser(
        prog="engine_c",
        description="LogiHub Engine C — Diagnosis & Outcome CLI"
    )
    sub = parser.add_subparsers(dest="command")

    # render-outcome subcommand
    ro = sub.add_parser("render-outcome", help="Render the 16-section SCM outcome report")
    ro.add_argument("--template", type=str, default=None, help="Path to outcome_template.md")
    ro.add_argument("--output", type=str, default=None, help="Path for output outcome_sample_full.md")
    ro.add_argument("--scenarios", type=str, default=None, help="(unused in C — scenarios loaded from mocks automatically)")

    # cross-check subcommand
    cc = sub.add_parser("cross-check", help="Run 15 cross-logic consistency rules on LogiHub output data")
    cc.add_argument("--data-dir", dest="data_dir", type=str, default=None,
                    help="Base directory containing data files (defaults to mocks/group_C_data & mocks/group_B_data)")

    args = parser.parse_args()

    if args.command == "render-outcome":
        sys.exit(cmd_render_outcome(args))
    elif args.command == "cross-check":
        from engine_c.cross_logic_check import cmd_cross_logic_check
        sys.exit(cmd_cross_logic_check(args))
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
