from django.urls import path

from . import change_views, offer_views, views

app_name = "catalogue"

urlpatterns = [
    path("units/<slug:slug>/join-forces/", views.join_forces, name="join_forces"),
    path("open-books/io-table/", views.io_table, name="io_table"),
    path("open-books/io-table/offers.csv", views.io_offers_csv, name="io_offers_csv"),
    path("open-books/io-table/inputs.csv", views.io_inputs_csv, name="io_inputs_csv"),
    path("open-books/io-table/tools.csv", views.io_tools_csv, name="io_tools_csv"),
    path("offer/", offer_views.offer_work, name="offer_work"),
    path("offer/again/", offer_views.offer_again, name="offer_again"),
    path("offer/done/<int:pk>/", offer_views.offer_done, name="offer_done"),
    path("offer/<slug:step>/", offer_views.offer_step, name="offer_step"),
    path("units/<slug:slug>/offers/add/", offer_views.old_start, name="offer_start"),
    path("units/<slug:slug>/offers/new/", offer_views.old_start, name="offer_new"),
    path("offers/<int:pk>/", views.offer_page, name="offer"),
    path("offers/<int:pk>/change/", change_views.offer_change, name="offer_change"),
    path("offers/<int:pk>/change/<slug:part>/", change_views.offer_change_part, name="offer_change_part"),
    path("offers/<int:pk>/take-out/", change_views.offer_take_out, name="offer_take_out"),
    path("offers/<int:pk>/recipe/", views.recipe_editor, name="recipe"),
    path("offers/<int:pk>/recipe/input/", views.recipe_add_input, name="add_input"),
    path("offers/<int:pk>/recipe/tool/", views.recipe_add_tool, name="add_tool"),
    path("offers/<int:pk>/recipe/<str:kind>/<int:row_pk>/remove/", views.recipe_remove, name="remove_row"),
    path("offers/<int:pk>/recipe/publish/", views.recipe_publish, name="publish"),
    path("inputs/<int:pk>/change/", views.change_input, name="change_input"),
    path("inputs/<int:pk>/switch/", views.switch_input, name="switch_input"),
    path("inputs/<int:pk>/confirm/", views.confirm_free, name="confirm_free"),
    path("items/search/", views.item_search, name="item_search"),
    path("items/<int:pk>/", views.item_page, name="item"),
]
