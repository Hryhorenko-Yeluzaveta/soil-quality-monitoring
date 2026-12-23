import time

from django.core.management.base import BaseCommand

from process_control.monitoring import check_devices

CHECK_INTERVAL_SECONDS = 30


class Command(BaseCommand):
    help = "Check actuator commands and device connection every 30 seconds."

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true', help="Check once and exit")

    def handle(self, *args, **options):
        self.stdout.write(self.style.SUCCESS("Device check started"))
        while True:
            for event in check_devices():
                self.stdout.write(f"[check] {event}")
            if options['once']:
                break
            time.sleep(CHECK_INTERVAL_SECONDS)
