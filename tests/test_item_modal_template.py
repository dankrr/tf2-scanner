import importlib
from pathlib import Path

import pytest
from flask import render_template
from bs4 import BeautifulSoup


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("STEAM_API_KEY", "x")
    monkeypatch.setenv("BPTF_API_KEY", "x")
    monkeypatch.setattr("utils.local_data.load_files", lambda *a, **k: ({}, {}))
    monkeypatch.setattr(
        "utils.price_loader.ensure_prices_cached",
        lambda refresh=False: Path("prices.json"),
    )
    monkeypatch.setattr(
        "utils.price_loader.ensure_currencies_cached",
        lambda refresh=False: Path("currencies.json"),
    )
    monkeypatch.setattr("utils.price_loader.build_price_map", lambda path: {})
    monkeypatch.setattr("utils.price_loader.PRICE_MAP_FILE", Path("price_map.json"))
    monkeypatch.setattr(
        "utils.price_loader.dump_price_map",
        lambda mapping, path=Path("price_map.json"): path,
    )
    mod = importlib.import_module("app")
    importlib.reload(mod)
    return mod.app


def test_killstreak_info_block(app):
    item = {
        "killstreak_name": "Professional Killstreak",
        "sheen_name": "Hot Rod",
        "sheen_color": "#8847ff",
        "sheen_colors": ["#8847ff"],
        "sheen_gradient_css": None,
        "killstreak_effect": "Fire Horns",
    }
    with app.app_context():
        html = render_template("_modal.html", item=item)
    soup = BeautifulSoup(html, "html.parser")
    info = soup.find("div", class_="killstreak-info")
    assert info is not None
    assert "Professional Killstreak" in info.text
    assert "Hot Rod" in info.text
    assert "Fire Horns" in info.text
    dot = info.find("span", class_="sheen-dot")
    assert dot is not None
    style = dot.get("style", "")
    assert "#8847ff" in style and "linear-gradient" not in style


def test_craftable_text_shown(app):
    item = {"craftable": True}
    with app.app_context():
        html = render_template("_modal.html", item=item)
    soup = BeautifulSoup(html, "html.parser")
    assert "Craftable" in soup.text


def test_uncraftable_text_shown(app):
    item = {"craftable": False}
    with app.app_context():
        html = render_template("_modal.html", item=item)
    soup = BeautifulSoup(html, "html.parser")
    assert "Uncraftable" in soup.text


def test_team_shine_gradient(app):
    item = {
        "killstreak_name": "Professional Killstreak",
        "sheen_name": "Team Shine",
        "sheen_color": "#cc3434",
        "sheen_colors": ["#cc3434", "#5885a2"],
        "sheen_gradient_css": "background: linear-gradient(90deg, #cc3434 50%, #5885a2 50%)",
    }
    with app.app_context():
        html = render_template("_modal.html", item=item)
    soup = BeautifulSoup(html, "html.parser")
    dot = soup.find("span", class_="sheen-dot")
    assert dot is not None
    style = dot.get("style", "")
    assert "linear-gradient" in style
    assert "#cc3434" in style and "#5885a2" in style


def test_grade_and_wear_badges(app):
    item = {
        "grade_name": "Assassin Grade",
        "wear_name": "Minimal Wear",
        "paintkit_name": "Warhawk",
    }
    with app.app_context():
        html = render_template("_modal.html", item=item)
    soup = BeautifulSoup(html, "html.parser")
    assert soup.find("span", class_="grade-assassin-grade") is not None
    assert "Minimal Wear" in soup.text
    assert "Warhawk" in soup.text


def test_grade_and_wear_badges_render_once_per_modal(app):
    item = {
        "grade_name": "Elite Grade",
        "wear_name": "Factory New",
        "paintkit_name": "Warhawk",
    }
    with app.app_context():
        html = render_template("_modal.html", item=item)
    soup = BeautifulSoup(html, "html.parser")
    badges = soup.select("span.grade-badge")
    wear_badges = soup.select("span.wear-badge")
    assert len(badges) == 1
    assert len(wear_badges) == 1


@pytest.mark.parametrize("finish,tracked", [
    (finish, tracked)
    for finish in ("war_paint", "decorated_weapon", "legacy_skin")
    for tracked in (False, True)
])
def test_decorated_card_badges(app, finish, tracked):
    tool = finish == "war_paint"
    paint = finish != "legacy_skin"
    item = {
        "quality": "Decorated Weapon", "quality_color": "#FAFAFA",
        "border_color": "#CF6A32", "base_name": "Rocket Launcher",
        "display_name": "Warhawk Rocket Launcher (Strange)",
        "composite_name": "Warhawk Rocket Launcher",
        "warpaint_name": "Warhawk", "has_strange_tracking": tracked,
        "finish_type": finish,
        "is_war_paint_tool": tool, "is_skin": not tool,
        "statclock_badge": "https://example.com/obsolete.png",
        "badges": [
            {"type": "warpaint", "icon_url": "https://example.com/paint.png", "title": "War Paint"},
            {"type": "statclock", "icon_url": "https://example.com/obsolete.png", "title": "StatTrak"},
            {"type": "strange_parts", "icon": "🔧", "title": "Strange Parts"},
        ],
    }
    with app.app_context():
        html = render_template("item_card.html", item=item)
    soup = BeautifulSoup(html, "html.parser")
    card = soup.select_one(".item-card")
    assert ("Strange" in card["title"]) == tracked
    assert "StatTrak" not in card["title"]
    assert len(soup.select(".statclock-badge")) == int(paint and tracked)
    assert bool(soup.select('img[src="https://example.com/obsolete.png"]')) == (paint and tracked)
    assert bool(soup.select('img[src="https://example.com/paint.png"]')) == paint
    assert soup.select_one(".strange-parts-badge .fa-wrench")


@pytest.mark.parametrize("craft,expected", [(None, ""), (0, ""), (5, " #5"), (999, " #999"), (1000, ""), (1001, "")])
def test_low_craft_number_title(app, craft, expected):
    item = {"quality": "Strange", "base_name": "Stylish DeGroot",
            "display_name": "Stylish DeGroot", "craft_number": craft, "badges": []}
    with app.app_context():
        html = render_template("item_card.html", item=item)
    soup = BeautifulSoup(html, "html.parser")
    assert soup.select_one(".item-card")["title"] == "Strange Stylish DeGroot" + expected
    badge = soup.select_one(".low-craft-badge")
    assert bool(badge) == bool(expected)
    if badge:
        assert badge.text.strip() == "#"
        assert badge["title"] == f"Low craft #{craft}"


def test_craft_title_does_not_duplicate_suffix(app):
    item = {"quality": "Strange", "base_name": "Stylish DeGroot #5",
            "craft_number": 5, "badges": []}
    with app.app_context():
        html = render_template("item_card.html", item=item)
    assert BeautifulSoup(html, "html.parser").select_one(".item-card")["title"] == "Strange Stylish DeGroot #5"


@pytest.mark.parametrize("item,expected", [
    ({"item_class":"supply_crate","base_name":"Winter 2026 Cosmetic Case"}, False),
    ({"base_name":"War Paint Case"}, False),
    ({"item_type_name":"Cosmetic Case"}, False),
    ({"item_class":"tf_wearable","base_name":"Some Hat"}, True),
    ({"finish_type":"war_paint","is_war_paint_tool":True,"base_name":"War Paint"}, True),
    ({"finish_type":"decorated_weapon","base_name":"Rocket Launcher"}, True),
    ({"finish_type":"legacy_skin","base_name":"Black Dahlia Pistol"}, True),
])
def test_grade_display_excludes_containers(app,item,expected):
    item = {"quality":"Unique","grade_name":"Elite Grade","display_name":"Item","badges":[],**item}
    with app.app_context():
        for template in ("item_card.html","_modal.html"):
            html = render_template(template,item=item)
            assert bool(BeautifulSoup(html,"html.parser").select(".grade-badge")) == expected


@pytest.mark.parametrize("grade,wear,container,expected", [
    ("Commando Grade","Factory New",False,"graded-wear"),
    ("Mercenary Grade","Field-Tested",False,"graded-wear"),
    (None,"Minimal Wear",False,"wear-badge"),
    ("Elite Grade",None,False,"grade-badge"),
    ("Elite Grade","Factory New",True,"wear-badge"),
    ("Elite Grade",None,True,None),
])
def test_card_combines_grade_and_wear(app, grade, wear, container, expected):
    item = {"quality":"Unique","grade_name":grade,"wear_name":wear,
            "base_name":"War Paint Case" if container else "Example Item","badges":[]}
    with app.app_context():
        card = BeautifulSoup(render_template("item_card.html", item=item), "html.parser")
        modal = BeautifulSoup(render_template("_modal.html", item=item), "html.parser")
    badges = card.select(".item-meta-badges .meta-badge")
    assert len(badges) == int(expected is not None)
    if expected:
        assert expected in badges[0]["class"]
        assert badges[0].text.strip() == (wear or grade)
    if expected == "graded-wear":
        assert "grade-" + grade.lower().replace(" ", "-") in badges[0]["class"]
        assert badges[0]["title"] == f"{grade} · {wear}"
        assert not card.select(".grade-badge")
        assert modal.select_one(".grade-badge").text.strip() == grade
    else:
        assert not card.select(".graded-wear")


def test_semantic_badges_on_item_card(app):
    item = {"quality":"Unique","base_name":"Hat","badges":[
        {"type":"spell","icon":"✨","title":"Headless Horseshoes"},
        {"type":"spell","icon":"🎃","title":"Pumpkin Bombs"},
        {"type":"unusual","icon":"★","title":"Unusual"},
    ]}
    with app.app_context():
        soup = BeautifulSoup(render_template("item_card.html",item=item),"html.parser")
    assert soup.select_one(".item-badges .fa-shoe-prints")
    assert soup.select_one('.item-badges img[src="/static/images/icons/pumpkin.svg"]')
    assert not soup.select_one(".item-badges .fa-star, .item-badges [data-icon='★']")


def test_unusual_and_paint_emoji_not_rendered(app):
    item = {"quality":"Unusual","base_name":"Hat","paint_hex":"#bb0000","paint_name":"Team Spirit","badges":[{"type":"unusual","icon":"★","title":"Unusual"},{"type":"paint","icon":"🎨","title":"Paint"},{"icon":"★","title":"Legacy unusual badge"}]}
    with app.app_context():
        soup = BeautifulSoup(render_template("item_card.html",item=item),"html.parser")
    badges = soup.select_one(".item-badges")
    assert badges.select_one(".paint-dot")
    assert not badges.select(".fa-star,[data-icon='★'],[data-icon='🎨']")
