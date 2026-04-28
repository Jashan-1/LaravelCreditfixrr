# engine_api/models.py

from django.db import models

class CreditProfileSnapshot(models.Model):
    """
    Stores the 'Compressed Brain' analysis from Phase 1.
    This JSON is used by the frontend dashboard AND the Phase 3 Letter Generator.
    """
    user_id = models.BigIntegerField(db_index=True)
    identity_i_q_s_id = models.BigIntegerField(null=True)
    
    # Store the entire analysis structure here
    # analysis_data = models.JSONField(default=dict)
    
    # High-level stats for fast dashboard queries
    # total_negative_items = models.IntegerField(default=0)
    urgent_action_count = models.IntegerField(default=0)
    health_score = models.IntegerField(default=0) # 0-100 score of "dispute health"
    
    # New separate analysis fields
    analysis_summary = models.JSONField(null=True, blank=True)
    analysis_inquiries = models.JSONField(null=True, blank=True)
    analysis_public_records = models.JSONField(null=True, blank=True)
    analysis_account_history = models.TextField(null=True, blank=True)
    analysis_personal_information = models.JSONField(null=True, blank=True)
    # Progressive analysis: per-category status for polling (see sql/001_add_analysis_progress_column.sql)
    analysis_progress = models.JSONField(null=True, blank=True)
    credit_score_summary = models.TextField(null=True, blank=True) # New field for AI-generated one-liner
    general_summary = models.JSONField(null=True, blank=True) # Executive Risk Summary
    
    # Link to previous analysis
    analysis_id = models.ForeignKey(
        'self', 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True, 
        related_name='next_analysis',
        db_column='analysis_id'
    )
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'report_ai_analysis'
        indexes = [
            models.Index(fields=['user_id', 'created_at']),
        ]