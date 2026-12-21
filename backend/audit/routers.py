class AuditRouter:
    """Route les modèles de l'app audit vers la base SQLite dédiée.

    La base 'audit' est alimentée par le collecteur externe (hors Django) :
    aucune migration Django n'est autorisée sur l'app audit.
    """

    app_label = 'audit'

    def db_for_read(self, model, **hints):
        if model._meta.app_label == self.app_label:
            return 'audit'
        return None

    def db_for_write(self, model, **hints):
        if model._meta.app_label == self.app_label:
            return 'audit'
        return None

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        if app_label == self.app_label:
            return False
        return None
