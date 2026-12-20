from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.operators import services


class Command(BaseCommand):
    help = "Staging only: make an existing account an operator, so it can open the operator pages."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True, help="the email address of an account that already exists")

    def handle(self, *args, **options):
        try:
            services.make_operator(options["email"])
        except services.OperatorError as e:
            if not services.on_staging():
                raise CommandError("This works only on staging: its .env needs the line UNICORN_STAGING=on.") from None
            raise CommandError(str(e)) from None
        self.stdout.write(
            "Done: this account is now an operator. Log in on the staging site and open "
            f"/{settings.ADMIN_PATH}/staging/ (the menu also shows 'Staging operator')."
        )
