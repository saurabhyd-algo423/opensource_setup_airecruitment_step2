import os
import smtplib
import ssl
from email.message import EmailMessage

from config import EMAIL_SENDER, EMAIL_SENDER_PASSWORD, EMAIL_RECEIVER

def send_hr_notification_email(evaluation_dict):
    """
    Sends a plain-text email notification to HR when an evaluation report is generated.
    """
    try:
        if not EMAIL_SENDER or not EMAIL_SENDER_PASSWORD or not EMAIL_RECEIVER:
            print("[Notification] Email credentials or receiver are not configured. Skipping HR email.")
            return False

        eval_data = evaluation_dict.get("evaluation", {})
        candidate = eval_data.get("candidateData", {})

        name = candidate.get("name", "Unknown Candidate")
        role = candidate.get("jobRole", "Unknown Role")
        overall_score = float(eval_data.get("overall_score", 0) or 0)
        recommendation = eval_data.get("recommendation", "")
        if not recommendation:
            if overall_score >= 85:
                recommendation = "Strong Hire"
            elif overall_score >= 70:
                recommendation = "Hire"
            elif overall_score >= 45:
                recommendation = "Consider with Reservations"
            else:
                recommendation = "Do Not Hire"

        duration = eval_data.get("interview_duration_formatted", "N/A")
        # pdf_url = eval_data.get("pdf_blob_url")

        subject = f"Interview Completed & Evaluation Report Ready — {name} ({role})"

        body_lines = [
            f"This is an automated notification to inform you that {name} has successfully completed the AI interview for the position of {role}.",
            "",
            "The evaluation report has been generated and is now ready for your review.",
            "",
            "Summary:",
            f"  Candidate Name : {name}",
            f"  Position       : {role}",
            f"  Overall Score  : {overall_score:.1f}/100",
            f"  Recommendation : {recommendation}",
            f"  Duration       : {duration}",
        ]

        # if pdf_url:
        #     body_lines += ["", "View Evaluation Report (PDF):", pdf_url]

        # body_lines += [
        #     "",
        #     "Please log in to the HR portal to view the complete evaluation report and supporting details.",
        # ]

        message = EmailMessage()
        message["From"] = EMAIL_SENDER
        message["To"] = EMAIL_RECEIVER
        message["Subject"] = subject
        message.set_content("\n".join(body_lines))

        context = ssl.create_default_context()
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=context) as smtp:
            smtp.login(EMAIL_SENDER, EMAIL_SENDER_PASSWORD)
            smtp.send_message(message)

        print(f"[Notification] HR email sent to {EMAIL_RECEIVER} for {name}")
        return True

    except Exception as e:
        print(f"[Notification] Failed to send HR email: {e}")
        return False
