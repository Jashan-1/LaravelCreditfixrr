# # report_compare_api/linker.py

# import logging
# import re
# from difflib import SequenceMatcher
# from django.db import connection

# logger = logging.getLogger(__name__)

# class ReportLinker:
#     def __init__(self, user_id, user_type):
#         self.user_id = user_id
#         self.user_type = user_type

#     def process_linking(self, preview=False):
#         """
#         Orchestrates the linking process.
        
#         Args:
#             preview (bool): If True, returns match details without updating DB.
#                             If False, performs bulk updates and returns counts.
#         """
#         try:
#             # Step 1: Find Report Metadata (Latest -> Previous)
#             reports = self._fetch_report_metadata()
            
#             # Handle "No reports found at all"
#             if not reports:
#                 msg = f"No reports found for User {self.user_id} (Type: {self.user_type})."
#                 logger.warning(msg)
#                 return {"status": "error", "message": msg}
            
#             # Handle "First Report" (No previous report linked)
#             if reports.get('status') == 'first_report':
#                 msg = f"Latest report (ID: {reports['new_id']}) is the first report. No previous report to link."
#                 logger.info(msg)
#                 return {"status": "success", "message": msg, "data": {"linked": False}}

#             new_id = reports['new_id']
#             old_id = reports['old_id']
            
#             logger.info(f"Linking User {self.user_id} ({'PREVIEW' if preview else 'LIVE'}): Report {new_id} -> {old_id}")

#             # --- FETCH DATA ---
#             # Fetching slightly more data (like status/balance) for better preview visualization
#             acc_cols = ['furnisher_name', 'account_number', 'credit_bureau_id', 'account_status', 'balance']
#             new_accts = self._fetch_table_data('account_histories', new_id, acc_cols)
#             old_accts = self._fetch_table_data('account_histories', old_id, acc_cols)

#             inq_cols = ['creditor_name', 'date_of_inquiry', 'credit_bureau'] 
#             new_inqs = self._fetch_table_data('inquiries', new_id, inq_cols)
#             old_inqs = self._fetch_table_data('inquiries', old_id, inq_cols)

#             # --- RUN MATCHING ---
#             acc_matches, acc_details = self._match_items(new_accts, old_accts, type="account")
#             inq_matches, inq_details = self._match_items(new_inqs, old_inqs, type="inquiry")

#             # --- RETURN RESULTS ---
#             if preview:
#                 return {
#                     "status": "success",
#                     "mode": "preview",
#                     "report_linkage": f"{new_id} -> {old_id}",
#                     "summary": {
#                         "accounts_total_new": len(new_accts),
#                         "accounts_matched": len(acc_matches),
#                         "inquiries_total_new": len(new_inqs),
#                         "inquiries_matched": len(inq_matches)
#                     },
#                     "details": {
#                         "accounts": acc_details, # Contains scores and full dicts for UI
#                         "inquiries": inq_details
#                     }
#                 }
#             else:
#                 # Execute DB Updates
#                 updated_acc = self._bulk_update('account_histories', 'account_history_id', acc_matches)
#                 updated_inq = self._bulk_update('inquiries', 'inquiry_id', inq_matches)

#                 return {
#                     "status": "success",
#                     "mode": "live",
#                     "report_linkage": f"{new_id} -> {old_id}",
#                     "accounts_linked": updated_acc,
#                     "inquiries_linked": updated_inq
#                 }

#         except Exception as e:
#             logger.error(f"Error in linking process: {e}", exc_info=True)
#             return {"status": "error", "message": str(e)}

#     # ==========================================
#     # CORE LOGIC
#     # ==========================================

#     def _match_items(self, new_items, old_items, type="account"):
#         """
#         Generic matching loop. Returns tuple: (list_of_id_pairs, list_of_details)
#         """
#         matches = [] 
#         details = [] 
#         matched_old_ids = set()

#         for new_item in new_items:
#             best_match = None
#             best_score = 0
            
#             for old_item in old_items:
#                 if old_item['id'] in matched_old_ids: continue

#                 # 1. Strict Filter (Must match Bureau)
#                 if type == "account":
#                     if new_item.get('credit_bureau_id') != old_item.get('credit_bureau_id'): continue
#                 else: # inquiry
#                     if new_item.get('credit_bureau') != old_item.get('credit_bureau'): continue

#                 # 2. Calculate Score
#                 score = 0
#                 if type == "account":
#                     score = self._calculate_account_score(new_item, old_item)
#                 else:
#                     score = self._calculate_inquiry_score(new_item, old_item)

#                 # 3. Keep Best Candidate
#                 # Threshold: 65 for accounts, strict for inquiries
#                 if score >= 65 and score > best_score:
#                     best_score = score
#                     best_match = old_item

#             if best_match:
#                 matches.append((new_item['id'], best_match['id']))
#                 matched_old_ids.add(best_match['id'])
                
#                 # Add to details for Preview Mode
#                 details.append({
#                     "score": best_score,
#                     "new": new_item,
#                     "old": best_match
#                 })
        
#         return matches, details

#     def _calculate_account_score(self, new, old):
#         score = 0
        
#         # A. Account Number Check
#         n_num = self._clean_string(new.get('account_number'))
#         o_num = self._clean_string(old.get('account_number'))
        
#         if n_num and o_num:
#             if n_num == o_num: 
#                 score += 50
#             elif n_num.endswith(o_num) or o_num.endswith(n_num): 
#                 score += 40
#             elif 'x' in n_num or 'x' in o_num: 
#                 # Handle masking: "123xxxx" vs "1234567"
#                 n_clean = n_num.replace('x', '')
#                 o_clean = o_num.replace('x', '')
#                 if n_clean and o_clean and (n_clean in o_clean or o_clean in n_clean):
#                     score += 35
        
#         # B. Furnisher Name Check
#         n_name = self._clean_string(new.get('furnisher_name'))
#         o_name = self._clean_string(old.get('furnisher_name'))
        
#         if n_name and o_name:
#             ratio = SequenceMatcher(None, n_name, o_name).ratio()
#             if ratio > 0.90: score += 50
#             elif ratio > 0.60: score += 30
#             elif n_name in o_name or o_name in n_name: score += 30
        
#         return score

#     def _calculate_inquiry_score(self, new, old):
#         # A. Strict Date Check (Inquiries rarely change dates)
#         n_date = str(new.get('date_of_inquiry') or "").strip()
#         o_date = str(old.get('date_of_inquiry') or "").strip()
        
#         if n_date != o_date: 
#             return 0

#         # B. Name Fuzzy Check
#         n_name = self._clean_string(new.get('creditor_name'))
#         o_name = self._clean_string(old.get('creditor_name'))
        
#         ratio = SequenceMatcher(None, n_name, o_name).ratio()
        
#         if ratio > 0.75: return 100
#         if (n_name in o_name) or (o_name in n_name): return 80
        
#         return 0

#     def _bulk_update(self, table_name, col_name, matches):
#         """
#         Executes efficient SQL batch update.
#         col_name: 'account_history_id' or 'inquiry_id'
#         matches: list of (new_id, old_id)
#         """
#         if not matches: return 0
        
#         # SQL expects: UPDATE table SET col = value WHERE id = condition_id
#         # Our match tuple is (new_id, old_id). We need to set col = old_id WHERE id = new_id.
#         # So params list must be [(old_id, new_id), ...]
#         params = [(old_id, new_id) for new_id, old_id in matches]
        
#         query = f"UPDATE {table_name} SET {col_name} = %s WHERE id = %s;"
        
#         with connection.cursor() as cursor:
#             cursor.executemany(query, params)
            
#         return len(matches)

#     # ==========================================
#     # DATA HELPERS
#     # ==========================================

#     def _fetch_report_metadata(self):
#         query = """
#             SELECT id, identity_i_q_id 
#             FROM identity_i_q_s 
#             WHERE user_id = %s AND user_type = %s 
#             ORDER BY created_at DESC LIMIT 1;
#         """
#         with connection.cursor() as cursor:
#             cursor.execute(query, [self.user_id, self.user_type])
#             row = cursor.fetchone()
            
#             if not row:
#                 return None # No reports exist

#             new_report_id = row[0]
#             old_report_id = row[1] # This is the pointer to previous report

#             if not old_report_id:
#                 return {'status': 'first_report', 'new_id': new_report_id}

#             return {'status': 'linked', 'new_id': new_report_id, 'old_id': old_report_id}

#     def _fetch_table_data(self, table_name, report_id, columns):
#         cols_str = ", ".join(columns)
#         query = f"""
#             SELECT id, {cols_str}
#             FROM {table_name}
#             WHERE report_id = %s AND user_id = %s;
#         """
#         with connection.cursor() as cursor:
#             cursor.execute(query, [report_id, self.user_id])
#             col_names = ['id'] + columns
#             return [dict(zip(col_names, row)) for row in cursor.fetchall()]

#     def _clean_string(self, s):
#         """Standardizes strings: removes special chars, lowercase."""
#         if not s: return ""
#         return re.sub(r'[^a-zA-Z0-9\s]', '', str(s)).lower().strip()



# report_compare_api/utils.py

import logging
import re
from difflib import SequenceMatcher
from django.db import connection

logger = logging.getLogger(__name__)

class ReportLinker:
    # --- Status Constants ---
    STATE_NEW = 1
    STATE_DELETED = 2
    STATE_IN_DISPUTE = 3
    STATE_NOT_DISPUTED = 4
    STATE_UPDATED_TO_POSITIVE = 5

    def __init__(self, user_id, user_type):
        self.user_id = user_id
        self.user_type = user_type

    def process_linking(self, preview=False):
        """
        Orchestrates linking AND status updates.
        """
        try:
            # Step 1: Find Report Metadata
            reports = self._fetch_report_metadata()
            
            if not reports:
                msg = f"No reports found for User {self.user_id}."
                return {"status": "error", "message": msg}
            
            # --- CHANGE 1: If First Report, do NOTHING. Just return success. ---
            if reports.get('status') == 'first_report':
                return {
                    "status": "success", 
                    "message": "First report detected. No linking required. Existing statuses preserved."
                }

            new_id = reports['new_id']
            old_id = reports.get('old_id') 

            logger.info(f"Linking User {self.user_id}: Report {new_id} -> {old_id}")

            # --- FETCH DATA ---
            acc_cols = ['furnisher_name', 'account_number', 'credit_bureau_id', 'current_round',
                        'bureau_dispute_status', 'creditor_dispute_status', 'review_status']
            
            inq_cols = ['creditor_name', 'date_of_inquiry', 'credit_bureau', 'current_round',
                        'bureau_dispute_status', 'creditor_dispute_status', 'review_status'] 
                        
            pi_cols = ['name', 'type', 'user_type', 'credit_bureau_id', 'current_round',
                       'bureau_dispute_status', 'creditor_dispute_status', 'review_status']
                       
            pr_cols = ['reference_number', 'furnisher_name', 'type', 'credit_bureau_id', 'current_round',
                       'bureau_dispute_status', 'creditor_dispute_status', 'review_status']

            new_accts = self._fetch_table_data('account_histories', new_id, acc_cols)
            new_inqs = self._fetch_table_data('inquiries', new_id, inq_cols)
            new_pis = self._fetch_table_data('personal_information', new_id, pi_cols)
            new_prs = self._fetch_table_data('public_records', new_id, pr_cols)

            old_accts = self._fetch_table_data('account_histories', old_id, acc_cols)
            old_inqs = self._fetch_table_data('inquiries', old_id, inq_cols)
            old_pis = self._fetch_table_data('personal_information', old_id, pi_cols)
            old_prs = self._fetch_table_data('public_records', old_id, pr_cols)

            # --- RUN MATCHING ---
            acc_results = self._categorize_items(new_accts, old_accts, type="account")
            inq_results = self._categorize_items(new_inqs, old_inqs, type="inquiry")
            pi_results = self._categorize_items(new_pis, old_pis, type="personal_information")
            pr_results = self._categorize_items(new_prs, old_prs, type="public_record")

            if preview:
                return {
                    "status": "success",
                    "mode": "preview",
                    "report_linkage": f"{new_id} -> {old_id}",
                    "new_report_id": new_id,
                    "previous_report_id": old_id,
                    "summary": {
                        "accounts": acc_results['counts'],
                        "inquiries": inq_results['counts'],
                        "personal_information": pi_results['counts'],
                        "public_records": pr_results['counts']
                    },
                    "details": {
                        "accounts_matched": acc_results['details'],
                        "accounts_deleted": acc_results['deleted_items_preview'],
                        "inquiries_matched": inq_results['details'],
                        "inquiries_deleted": inq_results['deleted_items_preview'],
                        "personal_info_matched": pi_results['details'],
                        "personal_info_deleted": pi_results['deleted_items_preview'],
                        "public_records_matched": pr_results['details'],
                        "public_records_deleted": pr_results['deleted_items_preview']
                    }
                }
            else:
                # --- EXECUTE DB UPDATES ---
                self._apply_updates('account_histories', 'account_history_id', acc_results, disputable_type=r'App\Models\AccountHistory')
                self._apply_updates('inquiries', 'inquiry_id', inq_results, disputable_type=r'App\Models\Inquiry')
                # personal_information has no personal_information_id column; only status fields update.
                self._apply_updates('personal_information', None, pi_results, disputable_type=r'App\Models\PersonalInformation')
                self._apply_updates('public_records', 'public_record_id', pr_results, disputable_type=r'App\Models\PublicRecord')

                return {
                    "status": "success",
                    "mode": "live",
                    "report_linkage": f"{new_id} -> {old_id}",
                    "new_report_id": new_id,
                    "previous_report_id": old_id,
                    "accounts_stats": acc_results['counts'],
                    "inquiries_stats": inq_results['counts'],
                    "personal_info_stats": pi_results['counts'],
                    "public_records_stats": pr_results['counts']
                }

        except Exception as e:
            logger.error(f"Error in linking process: {e}", exc_info=True)
            return {"status": "error", "message": str(e)}

    # ==========================================
    # CORE LOGIC: CATEGORIZE & MATCH
    # ==========================================

    def _categorize_items(self, new_items, old_items, type="account"):
        matched_pairs = []
        details = []
        matched_old_ids = set()
        matched_new_ids = set()

        # 1. Find Matches
        for new_item in new_items:
            best_match = None
            best_score = 0
            
            for old_item in old_items:
                if old_item['id'] in matched_old_ids: continue

                # --- Normalized Bureau Check ---
                if type in ("account", "personal_information", "public_record"):
                    if new_item.get('credit_bureau_id') != old_item.get('credit_bureau_id'): continue
                elif type == "inquiry":
                    n_bur = str(new_item.get('credit_bureau') or "").lower().strip()
                    o_bur = str(old_item.get('credit_bureau') or "").lower().strip()
                    if n_bur != o_bur: continue

                score = 0
                if type == "account":
                    score = self._calculate_account_score(new_item, old_item)
                elif type == "inquiry":
                    score = self._calculate_inquiry_score(new_item, old_item)
                elif type == "personal_information":
                    score = self._calculate_pi_score(new_item, old_item)
                elif type == "public_record":
                    score = self._calculate_pr_score(new_item, old_item)

                if score >= 65 and score > best_score:
                    best_score = score
                    best_match = old_item

            if best_match:
                matched_pairs.append((new_item, best_match))
                matched_old_ids.add(best_match['id'])
                matched_new_ids.add(new_item['id'])
                
                details.append({
                    "score": best_score,
                    "new": new_item, 
                    "old": best_match
                })

        # 2. Identify NEW (Unmatched)
        new_only_items = [item for item in new_items if item['id'] not in matched_new_ids]
        new_only_ids = [item['id'] for item in new_only_items]

        # 3. Identify DELETED
        deleted_items = [item for item in old_items if item['id'] not in matched_old_ids]
        deleted_ids = [item['id'] for item in deleted_items]

        return {
            "matched": matched_pairs,
            "new_ids": new_only_ids,
            "deleted_ids": deleted_ids,
            "details": details,
            "new_items_preview": new_only_items,
            "deleted_items_preview": deleted_items,
            "counts": {
                "matched": len(matched_pairs),
                "new": len(new_only_ids),
                "deleted": len(deleted_ids)
            }
        }

    # ==========================================
    # DATABASE UPDATES
    # ==========================================

    @staticmethod
    def _dispute_round_from_row(row):
        """dispute_cases.round from new row current_round; NULL when missing or empty."""
        r = row.get('current_round')
        if r is None:
            return None
        if isinstance(r, str) and not r.strip():
            return None
        try:
            return int(r)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _is_flagged_from_review_status(review_status):
        """0 / '0' → False, 1 / '1' → True, 2 / '2' or unknown → False."""
        if review_status is None:
            return False
        s = str(review_status).strip()
        if s in ('', 'None'):
            return False
        try:
            code = int(s)
        except ValueError:
            return False
        return code == 1

    def _apply_updates(self, table, link_col, data, disputable_type=None):
        cursor = connection.cursor()

        # 1. UPDATE MATCHED (Inherit Status from Old -> New)
        if data['matched']:
            update_map = {
                'bureau_dispute_status': 'bureau_dispute_status',
                'creditor_dispute_status': 'creditor_dispute_status',
                'review_status': 'review_status',
            }
            if link_col:
                update_map = {link_col: 'id', **update_map}
            cols = list(update_map.keys())
            set_clause = ", ".join([f"{col} = %s" for col in cols])
            
            params = []
            dispute_params = []
            
            for new_obj, old_obj in data['matched']:
                row_params = [old_obj.get(update_map[col]) for col in cols]
                row_params.append(new_obj['id'])
                params.append(tuple(row_params))
                
                b_status = old_obj.get('bureau_dispute_status')
                c_status = old_obj.get('creditor_dispute_status')
                r_status = old_obj.get('review_status')
                
                valid_b = b_status is not None and str(b_status).strip() not in ('', 'None')
                valid_c = c_status is not None and str(c_status).strip() not in ('', 'None')
                valid_r = r_status is not None and str(r_status).strip() not in ('', 'None')
                
                if (valid_b or valid_c or valid_r) and disputable_type:
                    dispute_params.append((
                        self.user_id,
                        disputable_type,
                        new_obj['id'],
                        self._dispute_round_from_row(new_obj),
                        self._is_flagged_from_review_status(r_status),
                    ))

            query = f"UPDATE {table} SET {set_clause} WHERE id = %s;"
            cursor.executemany(query, params)
            
            if dispute_params:
                dispute_query = """
                    INSERT INTO dispute_cases 
                    (user_id, disputable_type, disputable_id, status, round, is_flagged, created_at, updated_at) 
                    VALUES (%s, %s, %s, 'pending', %s, %s, NOW(), NOW());
                """
                cursor.executemany(dispute_query, dispute_params)

        # 2. UPDATE DELETED ITEMS (Mark Old as Deleted)
        if data['deleted_ids']:
            ids_tuple = tuple(data['deleted_ids'])
            
            del_cols = ['is_deleted', 'bureau_dispute_status', 'creditor_dispute_status', 'review_status']
            del_set = ", ".join([f"{col} = %s" for col in del_cols])
            del_vals = [1, self.STATE_DELETED, self.STATE_DELETED, str(self.STATE_DELETED)]
            
            query = f"UPDATE {table} SET {del_set} WHERE id IN %s;"
            cursor.execute(query, [*del_vals, ids_tuple])

    # ==========================================
    # HELPERS
    # ==========================================

    def _calculate_pi_score(self, new, old):
        score = 0
        n_name = self._clean_string(new.get('name'))
        o_name = self._clean_string(old.get('name'))
        
        if n_name and o_name:
            ratio = SequenceMatcher(None, n_name, o_name).ratio()
            if n_name == o_name: score += 40
            elif ratio > 0.80: score += 30
            elif n_name in o_name or o_name in n_name: score += 20
        
        n_type = self._clean_string(new.get('type'))
        o_type = self._clean_string(old.get('type'))
        if n_type and o_type and n_type == o_type:
            score += 30

        n_user_type = self._clean_string(new.get('user_type'))
        o_user_type = self._clean_string(old.get('user_type'))
        if n_user_type and o_user_type and n_user_type == o_user_type:
            score += 30
            
        return score

    def _calculate_pr_score(self, new, old):
        score = 0
        def match_exact(key):
            n_val = self._clean_string(new.get(key))
            o_val = self._clean_string(old.get(key))
            if n_val and o_val and n_val == o_val:
                return True, True
            elif n_val or o_val:
                return False, True
            return False, False
            
        ref_match, ref_valid = match_exact('reference_number')
        name_match, name_valid = match_exact('furnisher_name')
        type_match, type_valid = match_exact('type')
        
        if (ref_valid and not ref_match) or (name_valid and not name_match) or (type_valid and not type_match):
            return 0
            
        if ref_match: score += 40
        if name_match: score += 40
        if type_match: score += 20
        
        return score if score > 0 else 0

    def _calculate_account_score(self, new, old):
        score = 0
        n_num = self._clean_string(new.get('account_number'))
        o_num = self._clean_string(old.get('account_number'))
        
        if n_num and o_num:
            if n_num == o_num: score += 50
            elif n_num.endswith(o_num) or o_num.endswith(n_num): score += 40
            elif 'x' in n_num or 'x' in o_num: 
                n_clean = n_num.replace('x', '')
                o_clean = o_num.replace('x', '')
                if n_clean and o_clean and (n_clean in o_clean or o_clean in n_clean):
                    score += 35
        
        n_name = self._clean_string(new.get('furnisher_name'))
        o_name = self._clean_string(old.get('furnisher_name'))
        
        if n_name and o_name:
            ratio = SequenceMatcher(None, n_name, o_name).ratio()
            if ratio > 0.90: score += 50
            elif ratio > 0.60: score += 30
            elif n_name in o_name or o_name in n_name: score += 30
        
        return score

    def _calculate_inquiry_score(self, new, old):
        n_date = str(new.get('date_of_inquiry') or "")[:10].strip()
        o_date = str(old.get('date_of_inquiry') or "")[:10].strip()
        
        if n_date and o_date and n_date != o_date: 
            return 0

        n_name = self._clean_string(new.get('creditor_name'))
        o_name = self._clean_string(old.get('creditor_name'))
        
        if n_name == o_name: return 100
        if n_name in o_name or o_name in n_name: return 90
        
        ratio = SequenceMatcher(None, n_name, o_name).ratio()
        if ratio > 0.85: return 85
        
        return 0

    def _fetch_report_metadata(self):
        query = """
            SELECT id, identity_i_q_id 
            FROM identity_i_q_s 
            WHERE user_id = %s AND user_type = %s 
            ORDER BY created_at DESC LIMIT 1;
        """
        with connection.cursor() as cursor:
            cursor.execute(query, [self.user_id, self.user_type])
            row = cursor.fetchone()
            
            if not row: return None

            new_report_id = row[0]
            old_report_id = row[1] 

            if not old_report_id:
                return {'status': 'first_report', 'new_id': new_report_id, 'old_id': None}

            return {'status': 'linked', 'new_id': new_report_id, 'old_id': old_report_id}

    def _fetch_table_data(self, table_name, report_id, columns):
        cols_str = ", ".join(columns)
        query = f"""
            SELECT id, {cols_str}
            FROM {table_name}
            WHERE report_id = %s AND user_id = %s;
        """
        with connection.cursor() as cursor:
            cursor.execute(query, [report_id, self.user_id])
            col_names = ['id'] + columns
            return [dict(zip(col_names, row)) for row in cursor.fetchall()]

    def _clean_string(self, s):
        if not s: return ""
        return re.sub(r'[^a-zA-Z0-9\s]', '', str(s)).lower().strip()