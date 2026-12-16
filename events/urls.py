from django.urls import path
from . import views as v
urlpatterns=[
 path("",v.home,name="home"),path("events/<int:pk>/",v.public,name="public"),
 path("events/<int:pk>/apply/",v.application,name="apply"),path("workspace/",v.dashboard,name="dashboard"),
 path("workspace/new/",v.new,name="new"),path("workspace/<int:pk>/",v.workspace,name="workspace"),
 path("workspace/<int:pk>/registrations/<int:rid>/",v.contact,name="contact"),
 path("workspace/<int:pk>/talks/<int:tid>/",v.review,name="review"),
 path("workspace/<int:pk>/registrations/<int:rid>/edit-contact/",v.edit_contact,name="edit_contact"),
 path("workspace/<int:pk>/edit/",v.edit,name="edit"),
 path("workspace/<int:pk>/team/",v.team,name="team"),
 path("workspace/<int:pk>/schedule/<int:sid>/remove/",v.unschedule,name="unschedule"),
 path("workspace/<int:pk>/rooms/",v.room,name="room"),path("workspace/<int:pk>/schedule/",v.plan,name="plan"),
 path("workspace/<int:pk>/state/",v.state,name="state"),path("workspace/<int:pk>/export/",v.export,name="export"),
]
