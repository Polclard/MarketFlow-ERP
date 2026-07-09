"""Widgets that keep large pick-lists cheap to render.

A plain ``<select>`` bound to a ``ModelChoiceField`` renders one ``<option>``
per row in the queryset. With thousands of products or customers that turns a
single form into megabytes of HTML. ``AutocompleteSelect`` renders only the
*already-selected* option and lets a small JavaScript enhancement fetch the
rest on demand from a search endpoint.

This is safe because ``ModelChoiceField`` validates a submitted value against
its ``queryset`` (see ``ModelChoiceField.to_python``), never against the
options the widget happened to render — so trimming the rendered options does
not weaken server-side validation.
"""
from django import forms
from django.utils.translation import gettext_lazy as _


class AutocompleteSelect(forms.Select):
    """A ``<select>`` progressively enhanced into a search-as-you-type combo box.

    The widget only emits the ``js-autocomplete`` class plus ``data-*`` hooks;
    ``static/js/autocomplete.js`` does the enhancement. Without JavaScript the
    control still submits normally — it just shows only the current selection.
    """

    def __init__(self, attrs=None, choices=(), *, search_url="", placeholder=""):
        self.search_url = search_url
        self.placeholder = placeholder
        super().__init__(attrs, choices)

    def build_attrs(self, base_attrs, extra_attrs=None):
        attrs = super().build_attrs(base_attrs, extra_attrs)
        attrs["class"] = (attrs.get("class", "") + " js-autocomplete").strip()
        attrs["data-autocomplete-url"] = str(self.search_url)
        # Rendered inside the active-language request, so this resolves to the
        # translated string for the JS "no matches" hint.
        attrs["data-empty"] = str(_("No matches"))
        if self.placeholder:
            attrs["data-placeholder"] = str(self.placeholder)
        return attrs


class ProductAutocompleteSelect(AutocompleteSelect):
    """Autocomplete select that tags the selected product option with its image
    URL (``data-image``) so the purchase-order form can show a thumbnail — the
    same contract the old full ``<select>`` relied on."""

    def __init__(self, *args, **kwargs):
        self.images = {}
        super().__init__(*args, **kwargs)

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        url = self.images.get(str(value)) or self.images.get(value)
        if url:
            option["attrs"]["data-image"] = url
        return option


def limit_choices_to_selected(bound_field):
    """Trim a bound ``ModelChoiceField``'s rendered choices to just the blank
    option plus whatever is currently selected.

    Call from a form's ``__init__`` *after* ``super().__init__`` with the bound
    field (``self["fieldname"]``). Returns the selected model instance (or
    ``None``) so callers can, e.g., stash its image URL on the widget.
    """
    field = bound_field.field
    selected = bound_field.value()
    choices = []
    if field.empty_label is not None:
        choices.append(("", field.empty_label))

    instance = None
    if selected not in (None, "", "None"):
        instance = field.queryset.filter(pk=selected).first()
        if instance is not None:
            choices.append((instance.pk, field.label_from_instance(instance)))

    # Setting ``choices`` only affects rendering; validation still uses the
    # field's full ``queryset``.
    field.choices = choices
    return instance
