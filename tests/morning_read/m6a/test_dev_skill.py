"""Title and skill evidence on invented inputs."""

import math
import unittest

import numpy as np

from evals.dev_skill import scores


class SkillScoresTest(unittest.TestCase):
    def test_cosine_uses_document_frequency_and_both_lengths(self) -> None:
        jobs = [["python"], ["kafka"], ["python", "kafka"], ["python", "aws"]]
        actual = scores([["python", "kafka"], ["python"]], jobs, [""] * 4)
        python = 1 + math.log(5 / 4)
        kafka = 1 + math.log(5 / 3)
        self.assertAlmostEqual(actual[0, 0], math.sqrt(python / (python + kafka)))
        self.assertGreater(actual[0, 1], actual[0, 0])
        self.assertAlmostEqual(actual[0, 2], 1)
        self.assertGreater(actual[1, 0], actual[1, 2])
        self.assertGreater(actual[1, 2], actual[1, 3])
        self.assertEqual(actual[1, 1], 0)

    def test_only_whole_known_skills_supply_title_evidence(self) -> None:
        titles = [
            "Senior Go Developer",
            "Go-to-Market Planning",
            "Go To Market",
            "C++ Engineer",
            "C# Engineer",
            "JavaScript Developer",
            "Machine Learning Engineer",
            "Engineer, Learning Machine",
            "R&D",
            "Senior Engineer",
            "React Native Engineer",
        ]
        skills = ["go", "c++", "c", "java", "machine learning", "r", "engineer", "react"]
        actual = scores([[s] for s in skills], [[] for _ in titles], titles)
        expected = np.zeros((len(skills), len(titles)))
        expected[0, 0] = expected[1, 3] = expected[4, 6] = 1
        np.testing.assert_allclose(actual, expected)

    def test_union_deduplicates_titles_and_lists(self) -> None:
        actual = scores(
            [["sql", "python", "sql"]],
            [["sql", "sql"], ["python", "sql"], ["python"]],
            ["Python Python", "", "SQL"],
        )
        np.testing.assert_allclose(actual, [[1, 1, 1]])

    def test_no_evidence_and_empty_dimensions(self) -> None:
        self.assertEqual(scores([], [[]], [""]).shape, (0, 1))
        self.assertEqual(scores([[]], [], []).shape, (1, 0))
        actual = scores([[], ["python"]], [[], ["sql"]], ["Analyst", ""])
        np.testing.assert_array_equal(actual, np.zeros((2, 2)))
        with self.assertRaises(ValueError):
            scores([[]], [[]], [])

    def test_people_and_job_order_do_not_affect_scores(self) -> None:
        own = [["sql"], ["java", "python", "sql"], []]
        jobs = [["python", "sql"], [], ["java", "kafka", "sql"]]
        titles = ["Developer", "Python", "Engineer"]
        actual = scores(own, jobs, titles)
        reverse = scores(own[::-1], jobs[::-1], titles[::-1])
        np.testing.assert_array_equal(actual, reverse[::-1, ::-1])
