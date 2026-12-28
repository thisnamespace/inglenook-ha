"""The repository is public, so this keeps it fit to be."""
import json
import re
from pathlib import Path


def test_no_plans_and_no_addresses():
    """The repository is public. This reads what a visitor would."""
    root = Path(__file__).parents[1]
    for page in (*root.glob("*.md"), *root.glob("docs/*.md"), *root.glob("tests_ha/*.md")):
        said = page.read_text()
        assert not re.search(r"\b(?:roadmap|milestone|coming soon|we plan|will be added|next up)\b", said, re.I), page.name
        assert not re.search(r"\b(?:192\.168|10\.\d+)\.\d+\.\d+\b", said), page.name


def test_hacs_can_install_it():
    root = Path(__file__).parents[1]
    manifest = json.loads((root / "custom_components/inglenook/manifest.json").read_text())
    assert {"domain", "documentation", "issue_tracker", "codeowners", "name", "version"} <= set(manifest)
    assert (root / "custom_components/inglenook/brand/icon.png").exists()
    assert json.loads((root / "hacs.json").read_text())["name"] == manifest["name"]


def test_every_picture_and_page_the_front_page_points_to_is_here():
    root = Path(__file__).parents[1]
    for link in re.findall(r"\]\((?!https?:)([^)]+)\)", (root / "README.md").read_text()):
        assert (root / link).exists(), link


def test_the_licence_goes_with_every_copy():
    """HACS and copying by hand both take only the integration's own folder."""
    root = Path(__file__).parents[1]
    licence = (root / "LICENSE.md").read_text()
    assert "# PolyForm Noncommercial License 1.0.0" in licence
    assert licence.startswith("Required Notice: Copyright")
    assert (root / "custom_components/inglenook/LICENSE.md").read_text() == licence
