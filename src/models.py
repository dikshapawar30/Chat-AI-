from datetime import datetime

def file_document(filename, file_hash, status, columns, column_types):
    return {
        "filename": filename,
        "file_hash": file_hash,
        "status": status,   # active / inactive / deleted
        "columns": columns,
        "column_types": column_types,
        "upload_time": datetime.utcnow(),
    }

def token_usage_document(user_id, query, input_tokens, output_tokens, total_tokens, cost_estimate=0.0):
    return {
        "user_id": user_id,
        "query": (query[:200] if query else ""),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,
        "cost_estimate": cost_estimate,
        "timestamp": datetime.utcnow(),
        "billing_period": datetime.utcnow().strftime("%Y-%m")
    }

def admin_token_settings():
    return {
        "setting_type": "token_limits",
        "monthly_token_limit": 100000,
        "cost_per_1k_tokens": 0.002,
        "warning_threshold": 0.8,
        "updated_at": datetime.utcnow(),
    }
