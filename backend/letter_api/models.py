from django.db import models

class ViolationDetection(models.Model):
    """
    Model to store violation detection results for credit accounts.
    """
    account_data = models.JSONField(
        help_text="The account data submitted for violation detection."
    )
    account_number = models.CharField(
        max_length=100,
        help_text="Extracted account number for quick reference."
    )
    credit_bureau_id = models.CharField(
        max_length=100,
        default="Unknown",
        help_text="Extracted credit bureau ID for quick reference."
    )  # Added
    creditor_name = models.CharField(
        max_length=255,
        help_text="Extracted creditor name for quick reference."
    )
    account_analysis = models.JSONField(
        default=dict,
        help_text="Analysis metadata including account number, creditor name, and timestamp."
    )
    metro2_violations = models.JSONField(
        default=list,
        help_text="List of detected Metro-2 violations with details."
    )
    fcra_violations = models.JSONField(
        default=list,
        help_text="List of detected FCRA violations with details."
    )
    total_violations = models.IntegerField(
        default=0,
        help_text="Total number of violations detected."
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        help_text="Timestamp when the detection was performed."
    )
    updated_at = models.DateTimeField(
        auto_now=True,
        help_text="Timestamp when the record was last updated."
    )

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['account_number']),
            models.Index(fields=['created_at']),
            models.Index(fields=['credit_bureau_id']),  # Add this
        ]

    def __str__(self):
        return f"Violation Detection for Account {self.account_number} (Bureau ID: {self.credit_bureau_id}) on {self.created_at}"