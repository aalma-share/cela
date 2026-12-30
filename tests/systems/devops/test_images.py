"""The images of a work item come as files, and nothing else that is attached does."""

import json
import time
from pathlib import Path
from typing import Any
from unittest import mock

from systems.devops import images, run
from tests.systems.devops.test_run import OWN, SETTINGS, WithDevOps

PROJECT = "aaaaaaaa-0000-0000-0000-000000000000"
PNG = b"\x89PNG\r\n\x1a\n and more \r\n\xff"
JPEG = b"\xff\xd8\xff\xe0 and more"


def number(one: int) -> str:
    return f"bbbbbbbb-0000-0000-0000-{one:012}"


def address(one: int, name: str | None = "image.png", of: str = OWN) -> str:
    asked = f"?fileName={name}" if name else ""
    return f"{of}/{PROJECT}/_apis/wit/attachments/{number(one)}{asked}"


def image(*given: Any) -> str:
    return f'<div><img src="{address(*given)}" alt=Image><br></div>'


class WithAWorkItem(WithDevOps):
    def setUp(self) -> None:
        super().setUp()
        (self.here / "files").mkdir()
        self.folder = self.here / "left" / "r-1"

    def there_is(
        self,
        fields: dict[str, Any] | None = None,
        attached: dict[int, str] | None = None,
        comments: tuple[str, ...] = (),
    ) -> None:
        relations = [
            {
                "rel": "AttachedFile",
                "url": address(one, None),
                "attributes": {"name": name},
            }
            for one, name in (attached or {}).items()
        ]
        relations.append({"rel": "System.LinkTypes.Related", "url": f"{OWN}/1"})
        fields = {"System.TeamProject": "Example Project", "System.Id": 7} | (
            fields or {}
        )
        item = {"id": 7, "fields": fields, "relations": relations}
        said = [{"id": at, "text": text} for at, text in enumerate(comments, 1)]
        self.says()
        self.said["boards work-item show"] = (json.dumps(item), "", 0)
        self.said["rest"] = (json.dumps({"comments": said}), "", 0)
        self.write()

    def holds(self, *data: bytes) -> None:
        """Says what each thing attached has inside, by its number."""
        for one, each in enumerate(data, 1):
            (self.here / "files" / number(one)).write_bytes(each)

    def bring(self) -> Any:
        args = ["boards", "work-item", "images", "--id", "7"]
        request = {"args": args, "file": None, "images": str(self.folder)}
        return run.run(request, SETTINGS, "read")

    def came(self, ended: Any) -> list[dict[str, str]]:
        first, _, rest = ended.text.partition("\n")
        self.assertEqual((ended.outcome, first), ("done", "open each file to see it"))
        return json.loads(rest)


class WhatComes(WithAWorkItem):
    def test_from_the_texts_the_comments_and_what_is_attached(self) -> None:
        self.holds(PNG, JPEG, b"GIF89a...", b"RIFF1234WEBPVP8 ")
        self.there_is(
            {"System.Description": image(1), "Custom.Notes": f"![x]({address(2)})"},
            {3: "Screen shot.gif", 1: "again.png"},
            ("nothing", image(4, "a%20b.webp&amp;download=true")),
        )
        ended = self.bring()
        self.assertIsNone(ended.why)
        came = self.came(ended)
        self.assertEqual(
            [(Path(x["file"]).name, x["where"], x["name"]) for x in came],
            [
                ("1.gif", "attached", "Screen shot.gif"),
                ("2.png", "attached", "again.png"),
                ("3.jpg", "Custom.Notes", "image.png"),
                ("4.webp", "comment 2", "a b.webp"),
            ],
        )
        self.assertEqual(Path(came[1]["file"]).read_bytes(), PNG)
        self.assertEqual({Path(x["file"]).parent for x in came}, {self.folder})

    def test_each_one_is_asked_for_in_its_own_organization(self) -> None:
        self.holds(PNG)
        self.there_is({"System.Description": image(1)})
        ended = self.bring()
        item, comments, one = self.asked()
        self.assertEqual(item[3:5], ["--id", "7"])
        self.assertEqual(item[item.index("--organization") + 1], OWN)
        self.assertEqual(
            comments[comments.index("--url") + 1],
            f"{OWN}/Example%20Project/_apis/wit/workItems/7/comments"
            "?api-version=7.1-preview.4&$top=200",
        )
        self.assertEqual(
            one[one.index("--url") + 1],
            f"{OWN}/{PROJECT}/_apis/wit/attachments/{number(1)}?api-version=7.1",
        )
        self.assertEqual(one[:3], ["rest", "--method", "GET"])
        self.assertEqual(len(ended.ran), 4)

    def test_the_old_address_of_the_same_organization_is_taken(self) -> None:
        self.holds(PNG)
        old = "https://contoso.visualstudio.com/DefaultCollection"
        self.there_is({"System.Description": image(1, "image.png", old)})
        self.assertEqual(len(self.came(self.bring())), 1)
        url = self.asked()[2][4]
        self.assertTrue(url.startswith(f"{OWN}/{PROJECT}/_apis/"), url)

    def test_every_page_of_the_comments_is_read(self) -> None:
        self.holds(PNG, PNG)
        self.there_is(comments=(image(2),))
        first = {"comments": [{"id": 9, "text": image(1)}], "continuationToken": "a&b"}
        url = (
            f"{OWN}/Example%20Project/_apis/wit/workItems/7/comments"
            "?api-version=7.1-preview.4&$top=200"
        )
        last = self.said.pop("rest")
        start = "rest --method GET --url "
        self.said[f"{start}{url}&continuationToken=a%26b"] = last
        self.said[f"{start}{url}"] = (json.dumps(first), "", 0)
        self.write()
        came = self.came(self.bring())
        self.assertEqual([x["where"] for x in came], ["comment 9", "comment 1"])

    def test_with_none_it_says_so_and_leaves_no_folder(self) -> None:
        self.there_is({"System.Description": "text"})
        ended = self.bring()
        self.assertEqual((ended.outcome, ended.why), ("done", None))
        self.assertEqual(ended.text, "there is no image in the work item 7")
        self.assertFalse(self.folder.exists())

    def test_no_name_hides_an_image(self) -> None:
        self.holds(*[PNG] * 6)
        names = {1: "photo.JFIF", 2: "error v1.2", 3: "x.png ", 4: "whole.png"}
        texts = (
            image(4, "a.txt"),
            f'<a href="{address(5, ".env")}">x</a>',
            image(5, "server.key%20(2).png"),
            # A browser leaves these as they are in an address.
            f"![x[1].png]({address(6, 'v1.2%20client%27s%20(1).png')})",
        )
        self.there_is({"System.Description": " ".join(texts)}, names)
        ended = self.bring()
        self.assertIsNone(ended.why)
        self.assertEqual(len(self.came(ended)), 6)

    def test_however_a_text_shows_it(self) -> None:
        self.holds(PNG)
        one = address(1)
        for text in (
            f"![one\ntwo]({one})",
            f"![Capture \\[1.png]({one})",
            f"![a[b[c]]]({one})",
            f"![x][one]\n\n[one]: {one}",
            f"![x]( {one} )",
            f'<img alt="load > 5 s" src="{one}">',
            f"x <a and ![y]({one})",
            f"<IMG\nsrc={one}>",
            f"<a href='{one}'><img src='{one}'/></a>",
        ):
            with self.subTest(text):
                self.folder = self.folder.with_name(f"r-{abs(hash(text))}")
                self.there_is({"System.Description": text})
                ended = self.bring()
                self.assertEqual((len(self.came(ended)), ended.why), (1, None))


class WhatIsLeftOut(WithAWorkItem):
    def test_what_a_text_shows_from_elsewhere_is_said_and_a_link_is_not(self) -> None:
        self.holds(PNG, b"a log")
        linked = f'<a href="{address(1)}">{image(1)}</a>'
        log = f'<a href="{address(2, "a.log")}">log</a>'
        code = "if (![1,2].includes(x)) return;"
        self.there_is({"System.Description": linked + log + code})
        ended = self.bring()
        self.assertEqual((len(self.came(ended)), ended.why), (1, None))
        self.assertEqual(sum("--output-file" in x for x in self.asked()), 1)
        self.folder = self.folder.with_name("r-2")
        other = '<img src="https://other.example.com/x.png">'
        self.there_is({"System.Description": linked + log}, comments=(other,))
        ended = self.bring()
        self.assertEqual(len(self.came(ended)), 1)
        self.assertIn("left out: 1 that a text shows", ended.why)

    def test_what_is_no_image_never_comes(self) -> None:
        self.holds(b"PK\x03\x04", b"user;password", PNG, b"<svg></svg>", PNG)
        names = {1: "data.xlsx", 2: "false.png", 3: "id_rsa.png.pem", 4: "a.svg"}
        self.there_is(attached={**names, 5: "good.png"})
        ended = self.bring()
        self.assertEqual([x["name"] for x in self.came(ended)], ["good.png"])
        for said in (
            "data.xlsx (attached): by its name it is no PNG",
            "false.png (attached): what it has inside is not an image",
            "id_rsa.png.pem (attached): its name says that it holds a secret",
            "a.svg (attached): by its name it is no PNG",
        ):
            self.assertIn(said, ended.why)
        self.assertEqual([x.name for x in self.folder.iterdir()], ["1.png"])
        # The ones that are known by their name are not even asked for.
        self.assertEqual(sum("--output-file" in x for x in self.asked()), 2)

    def test_another_organization_or_host_is_not_asked(self) -> None:
        self.holds(PNG)
        texts = [
            image(1, "image.png", of)
            for of in (
                "https://dev.azure.com/other",
                "https://dev.azure.com.example.com/contoso",
                "https://contoso.example.com",
                "https://reader@dev.azure.com/contoso",
                "https://[/contoso",
            )
        ]
        self.there_is({"System.Description": " ".join(texts)})
        ended = self.bring()
        self.assertEqual(ended.text, "no image came of the work item 7")
        self.assertIn("5 that a text shows, whose address is not", ended.why)
        self.assertEqual(len(self.asked()), 2)

    def test_nothing_in_the_ticket_becomes_a_path_or_an_option(self) -> None:
        self.holds(PNG)
        self.there_is(
            {"System.Description": image(1, "..%2F..%2F--output-file%2Fx.png")}
        )
        came = self.came(self.bring())
        self.assertEqual(Path(came[0]["file"]), self.folder / "1.png")

    def test_too_large_too_many_or_too_late(self) -> None:
        self.holds(PNG, PNG + bytes(100), PNG)
        self.there_is(attached={2: "large.png", 1: "one.png", 3: "more.png"})
        limits = {"MOST": 1, "MOST_BYTES": 50}
        with mock.patch.multiple(images, **limits):
            ended = self.bring()
        self.assertEqual([x["name"] for x in self.came(ended)], ["one.png"])
        self.assertIn("large.png (attached): it has 121 bytes, and 50 is", ended.why)
        self.assertIn("more.png (attached): 1 is the most that come", ended.why)
        with mock.patch.object(images.limit, "left", return_value=-1):
            ended = self.bring()
        self.assertEqual(ended.text, "no image came of the work item 7")
        self.assertIn("there was no time for it", ended.why)

    def test_one_that_does_not_come_leaves_the_rest(self) -> None:
        self.holds(PNG)
        self.there_is(attached={2: "gone.png", 1: "one.png"})
        self.said["rest"] = ("", "ERROR: no comments for you", 1)
        self.write()
        ended = self.bring()
        self.assertEqual(len(self.came(ended)), 1)
        self.assertIn("gone.png (attached): ERROR: Not Found", ended.why)
        self.assertIn("comments that could not be read: ERROR: no", ended.why)

    def test_a_work_item_that_is_not_there_is_said(self) -> None:
        self.there_is()
        for text, said, code, why in (
            ("", "ERROR: TF401232: it does not exist", 1, "TF401232"),
            ("<html>", "", 0, "answered with something else"),
        ):
            self.said["boards work-item show"] = (text, said, code)
            self.write()
            ended = self.bring()
            self.assertEqual((ended.outcome, ended.text), ("failed", None))
            self.assertIn(why, ended.why)

    def test_comments_without_end_stop_in_time(self) -> None:
        self.holds(PNG)
        self.there_is({"System.Description": image(1)})
        again = {"comments": [], "continuationToken": "same"}
        self.said["rest"] = (json.dumps(again), "", 0)
        self.write()
        with mock.patch.object(images.limit, "left", return_value=1):
            ended = self.bring()
        self.assertEqual(ended.outcome, "done")
        self.assertIn("could not be read: there was no time for them", ended.why)

    def test_when_many_are_left_out_the_first_ones_are_said(self) -> None:
        self.there_is(attached={one: f"{one}.txt" for one in range(1, 31)})
        why = self.bring().why
        self.assertIn("20.txt", why)
        self.assertNotIn("21.txt", why)
        self.assertTrue(why.endswith("; and 10 more"))

    def test_one_that_cannot_be_written_is_said(self) -> None:
        self.holds(PNG)
        self.there_is(attached={1: "one.png"})
        full = OSError(28, "No space left")
        with mock.patch.object(images.files, "write_new", side_effect=full):
            ended = self.bring()
        self.assertIn("one.png (attached): it could not be written: No", ended.why)

    def test_a_long_text_takes_no_time(self) -> None:
        self.there_is()
        look = images._Look("contoso", lambda _: None, 0)
        began = time.monotonic()
        for text in (
            *("https://" * 100_000, "https://a/" + "_apis/wit/" * 90_000),
            *(
                "<img " * 200_000,
                "![" * 400_000,
                "![a](" * 200_000,
                "![a](" + " " * 900_000,
                "![a[b]" * 200_000,
            ),
            *("<img \"'" * 200_000, "<img '" * 200_000 + '"', "href='" * 200_000 + '"'),
        ):
            self.assertEqual(list(look._shown_in(text, "x")), [])
        self.assertLess(time.monotonic() - began, 10)
