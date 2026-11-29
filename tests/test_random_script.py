"""The "Random script" button on the home page, the user lists and the advanced search."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from django.http import HttpResponse, QueryDict
from django.test import RequestFactory

from scripts import views

TEMPLATES = Path(__file__).resolve().parent.parent / "scripts" / "templates"


def version(pk=7, slug=None, number="1.2.0", latest=True):
    return SimpleNamespace(script=SimpleNamespace(pk=pk, slug=slug), version=number, latest=latest)


# --- Where a picked script sends you ---------------------------------------------------------


@pytest.mark.parametrize(
    ("script_version", "url"),
    [
        (version(slug="sects"), "/script/sects"),
        (version(slug="sects", latest=False), "/script/sects/1.2.0"),
        (version(), "/script/7"),
        (version(latest=False), "/script/7/1.2.0"),
    ],
)
def test_a_picked_script_opens_by_its_custom_id_and_only_names_the_version_when_it_is_not_the_latest(
    script_version, url
):
    assert views.script_version_url(script_version) == url


# --- Picking ---------------------------------------------------------------------------------


class Rows:
    """Enough of a queryset for pick_random: it counts, orders and indexes."""

    def __init__(self, rows):
        self.rows = rows
        self.ordered_by = None

    def count(self):
        return len(self.rows)

    def select_related(self, *fields):
        return self

    def order_by(self, *fields):
        self.ordered_by = fields
        return self

    def __getitem__(self, index):
        return self.rows[index]


def test_nothing_is_picked_from_no_results():
    assert views.pick_random(Rows([])) is None


def test_every_result_can_be_picked_and_the_order_is_stable(monkeypatch):
    rows = Rows(["a", "b", "c"])
    picked = []
    for offset in range(3):
        monkeypatch.setattr(views.random, "randrange", lambda count, offset=offset: offset)
        picked.append(views.pick_random(rows))

    assert picked == ["a", "b", "c"]
    # A fixed order, or the same offset could land on different rows between the count and the fetch.
    assert rows.ordered_by == ("pk",)


# --- The view behaviour, independent of which list it is on -----------------------------------


class Listed:
    """Stands in for the list view below the mixin: records whether the page itself was rendered."""

    def get(self, request, *args, **kwargs):
        return HttpResponse("the list")

    def get_context_data(self, **kwargs):
        return {}


def list_view(path, rows):
    class View(views.RandomScriptMixin, Listed):
        def get_random_queryset(self):
            return Rows(rows)

    view = View()
    view.request = RequestFactory().get(path)
    return view


def test_random_redirects_to_one_of_the_results():
    view = list_view("/?search=sects&random=1", [version(slug="sects")])

    response = view.get(view.request)

    assert response.status_code == 302
    assert response.url == "/script/sects"


def test_random_with_no_results_shows_the_empty_list_and_says_why():
    view = list_view("/?search=nothing&random=1", [])

    response = view.get(view.request)

    assert response.content == b"the list"
    assert view.get_context_data()["random_script_not_found"] is True


def test_the_list_is_unchanged_without_random():
    view = list_view("/?search=sects", [version(slug="sects")])

    response = view.get(view.request)

    assert response.content == b"the list"
    assert view.get_context_data()["random_script_not_found"] is False


def test_the_random_link_keeps_the_filters_and_drops_paging_and_sorting():
    view = list_view("/script/search/results?author=Ada&tags=1&tags=2&page=3&sort=name", [])

    url = view.get_random_script_url()

    path, query = url.split("?")
    params = QueryDict(query)
    assert path == "/script/search/results"
    assert params.getlist("tags") == ["1", "2"]
    assert params["author"] == "Ada"
    assert params["random"] == "1"
    assert "page" not in params
    assert "sort" not in params


def test_the_advanced_search_results_pick_from_the_search_itself():
    assert views.AdvancedSearchResultsView.get_random_queryset is views.RandomScriptMixin.get_random_queryset
    assert issubclass(views.AdvancedSearchResultsView, views.RandomScriptMixin)


@pytest.mark.parametrize("view", [views.ScriptsListView, views.UserScriptsListView])
def test_the_filtered_lists_pick_from_their_filters(view):
    # Ahead of FilterView, so the random request is answered before the page is built.
    assert issubclass(view, views.FilteredRandomScriptMixin)
    assert view.__mro__.index(views.FilteredRandomScriptMixin) < view.__mro__.index(views.FilterView)


# --- The advanced search form's own button -----------------------------------------------------


def submitted_search(data):
    form = SimpleNamespace(fields={"author": None, "edition": None}, data=QueryDict(data))
    return views.AdvancedSearchView().form_valid(form)


def test_the_search_forms_random_button_goes_to_a_random_match():
    response = submitted_search("author=Ada&edition=3&random=1")

    path, query = response.url.split("?")
    assert path == "/script/search/results"
    assert QueryDict(query).dict() == {"author": "Ada", "edition": "3", "random": "1"}


def test_the_search_forms_submit_button_still_lists_the_results():
    response = submitted_search("author=Ada&edition=3")

    assert "random" not in QueryDict(response.url.split("?")[1])


# --- Templates ----------------------------------------------------------------------------------


def test_enter_in_a_home_filter_box_still_filters_rather_than_picking_at_random():
    # A form submitted with Enter uses its first submit button.
    source = (TEMPLATES / "scriptlist.html").read_text(encoding="utf-8")
    assert source.index("bootstrap_button 'Filter'") < source.index('name="random"')


def test_enter_on_the_search_form_still_searches():
    source = (TEMPLATES / "advanced_search.html").read_text(encoding="utf-8")
    assert source.index(">Submit</button>") < source.index('name="random"')
