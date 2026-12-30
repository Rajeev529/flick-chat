from django.urls import path
from django.contrib.sitemaps.views import sitemap
from chat import views
urlpatterns = [
    path("", views.home, name="home"),
    path("api/me/", views.api_me), path("api/signup/", views.api_signup), path("api/login/", views.api_login),
    path("api/logout/", views.api_logout), path("api/filter/", views.api_filter), path("owner/", views.owner),
    path("api/human/", views.api_human), path("api/friends/", views.api_friends), path("api/friend/", views.api_friend),
    path("safety/", views.page, {"slug": "safety"}, name="safety"), path("privacy/", views.page, {"slug": "privacy"}, name="privacy"),
    path("terms/", views.page, {"slug": "terms"}, name="terms"),
    path("api/dm/", views.api_dm),
    path("api/pay/order/", views.api_pay_order), path("api/pay/verify/", views.api_pay_verify),
    path("api/avatar/", views.api_avatar),
    path("api/friends/seen/", views.api_friends_seen), path("api/profile/", views.api_profile), path("api/block/", views.api_block),
    path("api/unblock/", views.api_unblock), path("api/blocks/", views.api_blocks),
    path("api/guest/", views.api_guest), path("api/dm/react/", views.api_dm_react),
    path("healthz", views.healthz),
    path("api/online/", views.online),
    path("robots.txt", views.robots),
    path("sitemap.xml", sitemap, {"sitemaps": {"s": views.Pages}}),
]
