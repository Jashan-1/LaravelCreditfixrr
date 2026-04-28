# import os
# from django.db import connection
# from groq import Groq

# def get_database_schema():
#     """Auto-detect PostgreSQL schema, tables, and columns"""
#     with connection.cursor() as cursor:
#         cursor.execute("""
#             SELECT table_name
#             FROM information_schema.tables
#             WHERE table_schema = 'public'
#         """)
#         tables = cursor.fetchall()
#         schema_info = {}

#         for table in tables:
#             table_name = table[0]
#             cursor.execute("""
#                 SELECT column_name, data_type, is_nullable
#                 FROM information_schema.columns
#                 WHERE table_name = %s
#                 ORDER BY ordinal_position
#             """, [table_name])
#             columns = cursor.fetchall()
#             schema_info[table_name] = {
#                 'columns': [
#                     {
#                         'name': col[0],
#                         'type': col[1],
#                         'nullable': col[2] == 'YES'
#                     } for col in columns
#                 ]
#             }
#     return schema_info

# groq_client = Groq(api_key=os.environ.get("GROQ_API_KEY"))

# def generate_sql_query(question, schema_info):
#     """Generate only a safe SQL query from the question and schema"""

#     schema_context = ""
#     for table_name, info in schema_info.items():
#         columns = ", ".join([f"{col['name']} ({col['type']})" for col in info['columns']])
#         schema_context += f"Table {table_name}: {columns}\n"

#     prompt = f"""
#     You are an expert SQL generator.

#     Given this PostgreSQL database schema:
#     {schema_context}

#     Convert the following question into a safe, syntactically correct SQL SELECT query:
#     {question}

#     Return ONLY the SQL query without any explanation or formatting.
#     """

#     response = groq_client.chat.completions.create(
#         messages=[{"role": "user", "content": prompt}],
#         model="openai/gpt-oss-20b",
#     )

#     return response.choices[0].message.content.strip()

# def generate_natural_language_answer(question, sql_query, formatted_results):
#     """
#     Generate a concise, user-friendly natural language answer 
#     for the given user question, SQL query, and results.
#     """
#     # Limit preview rows to avoid overflowing the prompt
#     results_preview = formatted_results[:5]

#     prompt = f"""
#     You are a helpful assistant answering user questions about a database.
#     The user asked: "{question}"
#     The SQL query used: {sql_query}
#     The resulting data (up to 5 rows, as JSON): {results_preview}

#     Please write a clear, friendly, short answer for the user explaining the result.
#     """

#     response = groq_client.chat.completions.create(
#         messages=[{"role": "user", "content": prompt}],
#         model="openai/gpt-oss-20b",
#     )
#     return response.choices[0].message.content.strip()




#--------------------------------------------------------------------------------
import os
from django.db import connection
from groq import Groq
import json
from django.db import ProgrammingError
import google.generativeai as genai

# --- Helper Function to Generate Your Schema Once ---
def generate_schema_for_hardcoding(whitelisted_tables):
    """
    Connects to the DB, inspects the whitelisted tables, and prints a 
    Python dictionary string that you can copy-paste to hardcode.
    """
    schema_info = {}
    with connection.cursor() as cursor:
        for table_name in whitelisted_tables:
            cursor.execute("""
                SELECT column_name, data_type, is_nullable
                FROM information_schema.columns
                WHERE table_name = %s
                ORDER BY ordinal_position
            """, [table_name])
            columns = cursor.fetchall()
            if not columns:
                print(f"# WARNING: Table '{table_name}' not found or has no columns.")
                continue

            schema_info[table_name] = {
                'columns': [
                    {'name': col[0], 'type': col[1], 'nullable': col[2] == 'YES'}
                    for col in columns
                ]
            }
    # Print the schema in a copy-paste-friendly format
    print("# --- Copy the schema below and paste it into the get_database_schema function ---")
    print("HARDCODED_SCHEMA = " + json.dumps(schema_info, indent=4))
    print("# -----------------------------------------------------------------------------")

# --- Main Script Execution for Schema Generation ---
if __name__ == '__main__':
    # Adding django project setup to run this script standalone
    import django
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'insights.settings') 
    django.setup()
    
    # Defining the only tables the AI is allowed to know about
    tables_to_scan = ['ai_insights', 'ai_tokens', 'identity_i_q_s']
    generate_schema_for_hardcoding(tables_to_scan)
# ----------------------------------------------------------------

def get_database_schema():
    """
    Returns the hardcoded, whitelisted database schema.
    Saves a database call and restricts AI access.
    """
    HARDCODED_SCHEMA = {
        "ai_tokens": {
            "user_identifier": "tokenable_id",
            "columns": [
                {"name": "id",             "type": "bigint",                               "nullable": False},
                {"name": "tokenable_type", "type": "character varying(191)",               "nullable": False},
                {"name": "tokenable_id",   "type": "bigint",                               "nullable": False},
                {"name": "token",          "type": "bigint",                               "nullable": False},
                {"name": "type",           "type": "smallint",                             "nullable": False},  # 0: Credit, 1: Debit
                {"name": "charge_type",    "type": "smallint",                             "nullable": False},  # 0: Recurring, 1: One Time
                {"name": "description",    "type": "character varying(191)",               "nullable": True},
                {"name": "deleted_at",     "type": "timestamp(0) without time zone",       "nullable": True},
                {"name": "created_at",     "type": "timestamp(0) without time zone",       "nullable": True},
                {"name": "updated_at",     "type": "timestamp(0) without time zone",       "nullable": True},
            ],
            "indexes": [
                {"name": "ai_tokens_pkey", "columns": ["id"], "type": "Primary Key Index"},
                {"name": "ai_tokens_tokenable_type_tokenable_id_index",
                 "columns": ["tokenable_type", "tokenable_id"], "type": "Index"},
            ],
        },
        "ai_insights": {
            "user_identifier": "user_id",
            "columns": [
                {"name": "id",               "type": "bigint",                               "nullable": False},
                {"name": "user_type",        "type": "character varying(191)",               "nullable": False},
                {"name": "user_id",          "type": "bigint",                               "nullable": False},
                {"name": "report_id",        "type": "bigint",                               "nullable": True},
                {"name": "insights",         "type": "json",                                 "nullable": True},
                {"name": "recommendations",  "type": "json",                                 "nullable": True},
                {"name": "summary",          "type": "json",                                 "nullable": True},
                {"name": "created_at",       "type": "timestamp(0) without time zone",       "nullable": True},
                {"name": "updated_at",       "type": "timestamp(0) without time zone",       "nullable": True},
                {"name": "deleted_at",       "type": "timestamp(0) without time zone",       "nullable": True},
            ],
            "indexes": [
                {"name": "ai_insights_pkey", "columns": ["id"], "type": "Primary Key Index"},
                {"name": "ai_insights_user_type_user_id_index",
                 "columns": ["user_type", "user_id"], "type": "Index"},
            ],
        },
        "account_histories": {
            "user_identifier": "user_id",
            "columns": [
                {"name": "id",                  "type": "bigint",                         "nullable": False},
                {"name": "user_id",             "type": "bigint",                         "nullable": False},
                {"name": "credit_bureau_id",    "type": "bigint",                         "nullable": False},
                {"name": "furnisher_name",      "type": "character varying(191)",         "nullable": True},
                {"name": "account_number",      "type": "character varying(191)",         "nullable": True},
                {"name": "account_type",        "type": "character varying(191)",         "nullable": True},
                {"name": "portfolio_type",      "type": "character varying(191)",         "nullable": True},
                {"name": "account_ownership",   "type": "character varying(191)",         "nullable": True},
                {"name": "account_status",      "type": "character varying(191)",         "nullable": True},
                {"name": "scheduled_monthly_payment", "type": "character varying(191)",   "nullable": True},
                {"name": "date_opened",         "type": "character varying(191)",         "nullable": True},
                {"name": "current_balance",     "type": "character varying(191)",         "nullable": True},
                {"name": "terms_duration",      "type": "character varying(191)",         "nullable": True},
                {"name": "high_credit",         "type": "character varying(191)",         "nullable": True},
                {"name": "credit_limit",        "type": "character varying(191)",         "nullable": True},
                {"name": "amount_past_due",     "type": "character varying(191)",         "nullable": True},
                {"name": "payment_status",      "type": "character varying(191)",         "nullable": True},
                {"name": "last_reported",       "type": "character varying(191)",         "nullable": True},
                {"name": "special_comment",     "type": "text",                           "nullable": True},
                {"name": "date_of_account_information", "type": "character varying(191)", "nullable": True},
                {"name": "date_of_last_payment", "type": "character varying(191)",        "nullable": True},
                {"name": "created_at",          "type": "timestamp(0) without time zone", "nullable": True},
                {"name": "updated_at",          "type": "timestamp(0) without time zone", "nullable": True},
                {"name": "user_type",           "type": "character varying(191)",         "nullable": True},
                {"name": "type",                "type": "smallint",                       "nullable": False},  # 1: Identity IQ, 2: Smartcredit
                {"name": "deleted_at",          "type": "timestamp(0) without time zone", "nullable": True},
                {"name": "worst_payment_status", "type": "character varying(191)",        "nullable": True},
                {"name": "account_unique_id",   "type": "character varying(191)",         "nullable": True},
                {"name": "report_id",           "type": "bigint",                         "nullable": True},
                {"name": "payment_history",     "type": "json",                           "nullable": True},
                {"name": "is_deleted",          "type": "integer",                        "nullable": True},
                {"name": "contacted",           "type": "integer",                        "nullable": False},
                {"name": "bureau_dispute_status",   "type": "smallint",                   "nullable": True},  # 0: Not Reported, 1: New, 2: Deleted, 3: In Dispute, 4: Not Disputed
                {"name": "creditor_dispute_status", "type": "smallint",                   "nullable": True},  # 0: Not Reported, 1: New, 2: Deleted, 3: In Dispute, 4: Not Disputed
                {"name": "account_history_id",  "type": "bigint",                         "nullable": True},
                {"name": "payment_frequency",   "type": "character varying(191)",         "nullable": True},
                {"name": "date_closed",         "type": "character varying(191)",         "nullable": True},
                {"name": "industry_type",      "type": "character varying(191)",         "nullable": True},
                {"name": "date_verified",       "type": "character varying(191)",         "nullable": True}
            ],
            "indexes": [
                {"name": "account_histories_pkey",        "columns": ["id"],      "type": "Primary Key Index"},
                {"name": "account_histories_user_id_index","columns": ["user_id"],"type": "Index"}
            ],
        },
        "identity_i_q_s": {
            "user_identifier": "user_id",
            "columns": [
                {"name": "id", "type": "bigint"},
                {"name": "user_id", "type": "bigint"},
                {"name": "pull_date", "type": "timestamp"},
                {"name": "report_date", "type": "timestamp"},
                {"name": "credentials", "type": "character varying"},
                {"name": "pull_status", "type": "integer"},
                {"name": "pull_status_string", "type": "character varying"},
                {"name": "created_at", "type": "timestamp"},
                {"name": "updated_at", "type": "timestamp"},
                {"name": "user_type", "type": "character varying"},
                {"name": "type", "type": "smallint"},
                {"name": "deleted_at", "type": "timestamp"},
                {"name": "reminder_sent", "type": "integer"},
                {"name": "email", "type": "character varying"},
                {"name": "slug", "type": "character varying"},
                {"name": "task_opened", "type": "boolean"},
                {"name": "report_category", "type": "integer"},
                {"name": "creditreport", "type": "json"},
                {"name": "identity_i_q_id", "type": "bigint"},
                {"name": "ai_report_violations", "type": "json"},
                {"name": "has_ai_insights", "type": "boolean"},
                {"name": "personal_information", "type": "json"},
                {"name": "credit_summary", "type": "json"},
                {"name": "credit_score", "type": "json"},
                {"name": "account_history", "type": "json"},
                {"name": "inquiry", "type": "json"},
                {"name": "public_record", "type": "json"},
                {"name": "credit_contact", "type": "json"}
            ]
        }
    }
    return HARDCODED_SCHEMA

groq_client = Groq(api_key=os.environ.get("GROQ_API_KEY_1"))


# ==============================================================================
# --- AGENT 0: THE ROUTER ---
# This is the function your views.py is looking for.
# ==============================================================================
def run_router_agent(question: str):
    """
    Classifies the user's question to determine the correct tool.
    """
    if not genai: return "DATABASE_QUERY"

    prompt = f"""
    You are an intelligent routing agent. Classify the user's question into one of two categories:

    1. `DATABASE_QUERY`: For questions about their personal credit data, accounts, or reports.
    2. `INTERNET_SEARCH`: For general knowledge questions about finance, laws, or organizations.

    User question: "{question}"
    Return ONLY the category name: `DATABASE_QUERY` or `INTERNET_SEARCH`.
    """
    try:
        model = genai.GenerativeModel('gemini-2.5-flash')
        response = model.generate_content(prompt)
        route = response.text.strip()
        if route in ["DATABASE_QUERY", "INTERNET_SEARCH"]:
            print(f"Router Agent classified question as: {route}")
            return route
        return "DATABASE_QUERY"
    except Exception as e:
        print(f"Error in router agent: {e}. Defaulting to DATABASE_QUERY.")
        return "DATABASE_QUERY"



def run_search_agent(question: str):
    """
    Answers general knowledge questions using Gemini's internal search.
    """
    if not genai:
         return {"status": "error", "natural_answer": "AI system not configured."}

    prompt = f"""
    You are the AI assistant for "Creditfixrr". Your tone is helpful and professional.
    Provide a clear and concise answer to the following user question using your internal knowledge and search capabilities.
    User Question: "{question}"
    """
    try:
        model = genai.GenerativeModel('gemini-2.5-flash')
        response = model.generate_content(prompt)
        return {
            "status": "success_internet_search",
            "natural_answer": response.text.strip(),
            "sql_query": None, "results": []
        }
    except Exception as e:
        print(f"Error in search agent: {e}")
        return {"status": "error", "natural_answer": "Sorry, I had trouble searching for that."}




def run_seeker_agent(question: str, user_id: int, previous_attempt: dict = None):
    """
    Agent 1: Generates a PostgreSQL query, hypothesizing about JSON content.
    """
    schema_info = get_database_schema()
    
    schema_context = ""
    for table_name, info in schema_info.items():
        identifier = info.get("user_identifier", "user_id") # Default to user_id
        columns = ", ".join([f"{col['name']} ({col['type']})" for col in info['columns']])
        schema_context += f"Table {table_name} (user identifier column is '{identifier}'): {columns}\n"
        if 'json_examples' in info:
            schema_context += "JSON Query Examples:\n"
            for example in info['json_examples'].values():
                schema_context += f"  - {example}\n"

    feedback_context = ""
    if previous_attempt:
        feedback_context = f"""
        ### IMPORTANT FEEDBACK ON PREVIOUS ATTEMPT ###
        Your previous query failed.
        **Previous Query:** `{previous_attempt['query']}`
        **Reason for Failure:** `{previous_attempt['reason']}`

        A "zero results" failure means your assumptions about the data's location or conditions were incorrect. You **MUST** formulate a new query with a different strategy.

        **DO NOT GENERATE THE SAME QUERY AGAIN.**

        Consider these alternative approaches:
        1.  **Change the Date Logic:** The user might mean "the last 30 days" instead of "the last calendar month." Try using `NOW() - INTERVAL '30 days'`.
        2.  **Look in a Different Table:** Look into a different table that might contain the data.
        3.  **Use a Different Type of Column:** Use a different type of column that might contain the data.

        Analyze the user's question again and generate a completely new query based on this feedback.
        """

    prompt = f"""
You are an expert PostgreSQL query generator.

RULES:
1.  Generate a SINGLE `SELECT` query only.
2.  **CRITICAL**: You MUST filter by the user's ID. For each table, use the specific user identifier column mentioned in the schema description.
    - Example: `... FROM account_histories WHERE user_id = {user_id}`
    - Example: `... FROM ai_tokens WHERE tokenable_id = {user_id}`
3.  **DO NOT use placeholders like `:user_id` or `?`. Always write the actual numeric ID `{user_id}` directly into the query.**
4.  **JSON COLUMNS**: Never select a whole JSON blob. Always extract specific fields using `->` or `->>`.
5.  **CASE-INSENSITIVE COMPARISONS**: For all text-based `WHERE` clauses, you **MUST** use the `LOWER()` function to ensure the comparison is case-insensitive.
    - **Correct Example**: `WHERE LOWER(account_status) = 'open'`
    - **Incorrect Example**: `WHERE account_status = 'Open'`
6.  **SMART SUMMARIES FOR COUNTS**: When a user asks "how many" or to "count" items (like accounts, loans, inquiries), do not just `COUNT(*)`. Instead, you **MUST provide a summary by grouping by a relevant status column** (e.g., `account_status`, `pull_status`) and counting the items in each group. This gives a much more useful breakdown.
7.  **COUNT UNIQUE ACCOUNTS**: When counting accounts, use `COUNT(DISTINCT account_number)` to ensure you are counting unique real-world accounts, not just historical rows. Combine this with the smart summary rule when appropriate.
8. Based on user's query **DO NOT** assume the table name, column name, or other details, always look into the schema to find the correct answer which the user is asking for.
For example: If the user asks "How many revolving accounts do I have in total?", you must look into the schema to find the correct answer can be both "account_type" like "Revolving" and "account_detail" like "Revolving Account" and then count the number of unique accounts and answer instead of looking for column named "revolving_accounts".

Database Schema:
{schema_context}

User Question: "{question}"

Based on the schema and rules, here is the best SQL query to answer the question:
"""

    try:
        model = genai.GenerativeModel('gemini-2.5-flash')
        response = model.generate_content(prompt)
        query = response.text.strip().replace('```sql', '').replace('```', '').strip()
        return query
    except Exception as e:
        print(f"Error in Gemini seeker agent: {e}")
        return "SELECT 'Error generating SQL query';"

# --- Agent 2: The Guardian (Validator & Executor) ---

def run_guardian_agent(sql_query: str):
    """
    Agent 2: Executes the query and assesses the result.
    Returns a dictionary with status, data, and potential error messages.
    """

    query_lower = sql_query.lower()
    if "user_id" not in query_lower and "tokenable_id" not in query_lower:
        return {"status": "error", "data": None, "reason": "Query is missing the mandatory user filter (user_id or tokenable_id)."}

    try:
        with connection.cursor() as cursor:
            cursor.execute(sql_query)
            columns = [col[0] for col in cursor.description]
            results = [dict(zip(columns, row)) for row in cursor.fetchall()]

            if not results:
                return {"status": "low_confidence", "data": [], "reason": "The query ran successfully but returned no results. The data might be in a different table or JSON path."}
            
            return {"status": "high_confidence", "data": results, "reason": None}

    except ProgrammingError as e:
        return {"status": "error", "data": None, "reason": f"SQL Syntax Error: {e}"}
    except Exception as e:
        return {"status": "error", "data": None, "reason": f"An unexpected error occurred: {e}"}

# --- Agent 3: The Communicator (Natural Language Presenter) ---

def run_communicator_agent(question: str, sql_query: str, results: list):
    """
    Agent 3: Generates a friendly, branded natural language answer.
    """
    results_preview = json.dumps(results[:5], indent=2, default=str) # Show up to 5 rows

    prompt = f"""
You are the AI assistant for "Creditfixrr", an AI-powered credit repair software. Your tone is helpful, professional, and empowering.

The user asked: "{question}"

To answer this, I ran the following database query:
`{sql_query}`

And I found the following data (sample of up to 5 results):
{results_preview}

Based on this data, provide a clear and concise answer to the user. Start your response with "As your Creditfixrr AI assistant, I looked into that for you." Address the user directly and present the key information from the data. If there are multiple items, summarize them neatly.
"""

    try:
        model = genai.GenerativeModel('gemini-2.5-flash')
        response = model.generate_content(prompt)
        return response.text.strip()
    except Exception as e:
        print(f"Error in Gemini communicator agent: {e}")
        return "I found the data, but had trouble summarizing it."


# --- Main Orchestrator ---

def handle_user_query(question: str, user_id: int, max_retries: int = 2):
    if not genai:
        return {"status": "error", "natural_answer": "AI system is not configured."}

    attempt = 0
    previous_attempt_info = None
    sql_query = ""
    
    while attempt < max_retries:
        # The internal logic remains the same...
        sql_query = run_seeker_agent(question, user_id, previous_attempt_info)
        execution_result = run_guardian_agent(sql_query)
        
        if execution_result["status"] == "high_confidence":
            natural_answer = run_communicator_agent(question, sql_query, execution_result["data"])
            # It now returns a dictionary, which fixes the crash
            return {
                "status": "success", "natural_answer": natural_answer,
                "sql_query": sql_query, "results": execution_result["data"]
            }
        
        attempt += 1
        previous_attempt_info = {"query": sql_query, "reason": execution_result["reason"]}

    # Final error return is also a dictionary
    return {
        "status": "error", "natural_answer": "I tried a few ways but couldn't find an answer.",
        "sql_query": sql_query, "results": []
    }