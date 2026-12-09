from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Crea datos de prueba: preferencias y dos lotes terminados para u_123 (pendiente)."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Borra los datos antes de crearlos.")

    def handle(self, *args, **options):
        self.stdout.write(self.style.WARNING("seed: pendiente de implementar (los modelos aún no existen)."))
