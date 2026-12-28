"""Conversions worked out at home: no model, no network."""
import pytest

from custom_components.inglenook.convert import convert


@pytest.mark.parametrize(
    "text, reply",
    [
        ("convert 6 ounces to grams", "6 ounces is about 170 grams"),
        ("Convert six ounces to grams.", "6 ounces is about 170 grams"),
        ("6 oz in g", "6 ounces is about 170 grams"),
        ("what's 6oz in grams?", "6 ounces is about 170 grams"),
        ("how many grams in 6 ounces", "6 ounces is about 170 grams"),
        ("how many grams are there in six ounces", "6 ounces is about 170 grams"),
        ("how many grams is 6 ounces", "6 ounces is about 170 grams"),
        ("what is 350 fahrenheit in celsius", "350 degrees Fahrenheit is about 177 degrees Celsius"),
        ("what's 350°F in °C", "350 degrees Fahrenheit is about 177 degrees Celsius"),
        ("what is 20 degrees celsius in fahrenheit", "20 degrees Celsius is 68 degrees Fahrenheit"),
        ("what's minus 5 celsius in fahrenheit", "minus 5 degrees Celsius is 23 degrees Fahrenheit"),
        ("how many ml in a pint", "1 pint is about 568 millilitres"),
        ("how many millilitres in half a pint", "0.5 pints is about 284 millilitres"),
        ("half a pound in grams", "0.5 pounds is about 227 grams"),
        ("what's a quarter of a pound in grams", "0.25 pounds is about 113 grams"),
        ("two and a half pounds in kilos", "2.5 pounds is about 1.13 kilograms"),
        ("how many kilometres in 26.2 miles", "26.2 miles is about 42.2 kilometres"),
        ("twenty six miles in kilometres", "26 miles is about 41.8 kilometres"),
        ("what is 5 foot 10 in centimetres", "5 feet 10 inches is about 178 centimetres"),
        ("what's five feet ten inches in metres", "5 feet 10 inches is about 1.78 metres"),
        ("180 cm in feet", "180 centimetres is about 5 feet 11 inches"),
        ("70 kilos in stone", "70 kilograms is about 11 stone"),
        ("what is 11 stone 4 in kg", "11 stone 4 pounds is about 71.7 kilograms"),
        ("8 ounces in metric", "8 ounces is about 227 grams"),
        ("5 miles in metric", "5 miles is about 8.05 kilometres"),
        ("2 litres in imperial", "2 litres is about 3.52 pints"),
        ("how many inches in a foot", "1 foot is 12 inches"),
        ("1 kg in grams", "1 kilogram is 1,000 grams"),
        ("please can you convert 1/2 a pound into grams", "0.5 pounds is about 227 grams"),
        ("one hundred and fifty grams in ounces", "150 grams is about 5.29 ounces"),
    ],
)
def test_conversions(text, reply):
    assert convert(text) == reply


@pytest.mark.parametrize(
    "text",
    [
        "how tall is a giraffe",
        "how many ounces of flour in a cup",  # depends on the flour
        "how many cups in a pint",  # a cup isn't one size
        "convert 100 grams to cups",
        "how many grams in 6 inches",  # makes no sense, so let the model say so
        "how many dollars in 5 pounds",  # money
        "5 pounds in euros",
        "what's 5 pounds",
        "how many feet does a spider have",
        "set the heating to 20 celsius",
        "in 5 minutes turn off the light",
        "how many miles to Leeds",
        "what is 6 in grams",
        "convert ounces to grams",
        "",
    ],
)
def test_anything_else_is_left_alone(text):
    assert convert(text) is None


def test_pints_are_left_alone_outside_the_uk():
    assert convert("how many ml in a pint", uk=False) is None
    assert convert("6 ounces in grams", uk=False) == "6 ounces is about 170 grams"


@pytest.mark.parametrize("said", ["nineteen ninety grams in kilos", "one two grams in ounces", "10 stone 7 inches in kilos", "5 foot 10 pounds in metres"])
def test_what_is_not_one_number_or_one_measure(said):
    assert convert(said) is None


def test_next_to_nothing_is_not_nothing():
    assert convert("1 mg in stone") == "1 milligram is about less than 0.0001 stone" or "less than" in convert("1 mg in stone")
    assert convert("two hundred and twenty six grams in kilos").startswith("226 grams")
