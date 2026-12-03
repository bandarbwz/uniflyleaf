"""Local answer endpoint sharing the classification API's bounded JSON transport."""

from university_api.answering import answer_question
from university_api.transport import ClassificationHandler


class AnsweringHandler(ClassificationHandler):
    """This local endpoint is not a public authenticated chat application."""

    service_name = "Handbook answering"

    def process_question(self, question: str) -> dict:
        """Use reviewed knowledge rather than interpreting classifier labels as answers."""
        return answer_question(question)

    def do_GET(self):
        """Liveness does not claim that source validation has already succeeded."""
        self.send_json(
            200,
            {
                "status": "alive",
                "knowledge_version": "handbook-v3",
                "knowledge_ready_verified": False,
            },
        )
