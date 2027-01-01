"""Install, update, and manage Minecraft mods. Try '%(prog)s command --help'"""

from argparse import ArgumentParser
from hashlib import sha512
from os import environ, getenv, listdir, replace
from pathlib import Path
from platform import system
from re import match

from requests import get

__version__ = "v3.1.271.dev1"

USER_AGENT = f"Josiah-Jarvis/MCMU/{__version__} (josiah-jarvis.github.io/MCMU)"


def query(endpoint: str, parameters: dict | None = None) -> dict:
    """Query's the Modrinth API

    Arguments:
        endpoint -- The api endpoint, eg. 'project'

    Keyword Arguments:
        parameters -- A dictionary of parameters to pass to the API

    Raises:
        DeprecationWarning: The API is deprecated
        UserWarning: If 404
        RuntimeError: If request invalid

    Returns:
        _description_
    """
    response = get(
        url=f"https://api.modrinth.com/v2/{endpoint}",
        params=parameters,
        headers={'User-Agent': USER_AGENT},
        timeout=10
    )
    if response.status_code == 410:
        raise DeprecationWarning("Modrinth API deprecated")
    if response.status_code == 404:
        raise UserWarning(f"https://api.modrinth.com/v2/{endpoint} not found")
    if response.status_code == 400:
        raise RuntimeError("API request invalid")
    return response.json()


try:
    MOD_DIR = Path(environ['MCMU_MOD_PATH'])
    print(f"MCMU_MOD_PATH={MOD_DIR}")
except KeyError:
    if system() == "Darwin":
        MOD_DIR = Path(
            Path.home(), "Library/Application Support/minecraft/mods/"
        )
    elif system() == "Windows":
        MOD_DIR = Path(getenv('APPDATA'), ".minecraft\\mods\\")
    else:  # Should be linux or other unix like systems
        MOD_DIR = Path(Path.home(), ".minecraft/mods/")

try:
    if not MOD_DIR.exists():
        raise FileNotFoundError(f"Mod directory '{MOD_DIR}' does not exist")
except FileNotFoundError as e:
    raise SystemExit(1) from e


modrinth_data = {'categories': [], 'loaders': [], 'game_versions': []}
for modrinth_category in query("tag/category"):
    if modrinth_category['project_type'] == "mod":
        modrinth_data['categories'].append(modrinth_category['name'])
for modrinth_loader in query("tag/loader"):
    if "mod" in modrinth_loader['supported_project_types']:
        modrinth_data['loaders'].append(modrinth_loader['name'])
for modrinth_game_version in query("tag/game_version"):
    if modrinth_game_version['version_type'] == "release":
        modrinth_data['game_versions'].append(modrinth_game_version['version'])


try:
    GAME_VERSION = environ['MCMU_GAME_VERSION']
    if GAME_VERSION in modrinth_data['game_versions']:
        print(f"MCMU_GAME_VERSION={GAME_VERSION}")
    else:
        print(f"Game version '{GAME_VERSION}' not valid, setting to default")
        raise ValueError("Game version not a valid game version")
except (KeyError, ValueError):
    GAME_VERSION = "27.1"

try:
    MOD_LOADER = environ['MCMU_MOD_LOADER']
    if MOD_LOADER in modrinth_data['loaders']:
        print(f"MCMU_MOD_LOADER={MOD_LOADER}")
    else:
        print(f"Mod loader '{MOD_LOADER}' not valid, setting to default")
        raise ValueError("Mod loader not a valid mod loader")
except (KeyError, ValueError):
    MOD_LOADER = "fabric"


def list_mods(mod_path: Path, game_version: str, loader: str) -> dict:
    """Gets a list of installed mods"""
    mods = {}
    for mod in listdir(mod_path):
        m = match(r'^(.*?)_version_(.*)\.(?:jar|jar.disabled)$', mod)
        try:
            mods[m.group(1)] = Mod(
                name=m.group(1),
                mod_folder=mod_path,
                game_version=game_version,
                loader=loader
            )
            mods[m.group(1)].installed(
                mod_version=m.group(2),
                file_name=Path(mod_path, mod)
            )
        except AttributeError:
            continue

    return mods


def ask(question: str, assume_yes: bool = False) -> bool:
    """Ask a question"""
    if assume_yes:
        print(f"{question} [Y/n]: Y")
        return True
    return input(f"{question} [Y/n]: ").lower() in ("y", "")


class Mod:
    """Mod utilities"""
    def __init__(
        self,
        name: str,
        mod_folder: Path,
        game_version: int,
        loader: str
    ):
        self.name = name
        self.mod_folder = mod_folder
        self.game_version = game_version
        self.loader = loader

        # Unused in __init__, used later
        self.mod = {
            "version": False,
            "file_name": False,
            "installed": False,
            "enabled": False
        }

    def __get_latest_version(self, channel: list | None = None) -> dict:
        """Gets latest version"""
        if channel is None:
            channel = ['release']
        version_params = {
            'loaders': f'["{self.loader}"]',
            'game_versions': f'["{self.game_version}"]',
            'include_changelog': 'false'
        }
        latest_version = {'version_number': "0"}
        for mod_version in query(
            f"project/{self.name}/version", version_params
        ):
            if mod_version[
                'version_type'
            ] in channel and mod_version[
                "version_number"
            ] > latest_version[
                "version_number"
            ]:
                latest_version = mod_version  # Set to latest version if newer
        return latest_version   # Return the latest version

    def install(
        self,
        channel: list | None = None,
        ask_user: bool = True,
        assume_yes: bool = False
    ) -> bool:
        """Install a mod from Modrinth"""
        if channel is None:
            channel = ['release']
        if self.mod['installed']:
            return True
        if self.mod['version']:  # Were installing a specific version
            api_response = query(
                f"project/{self.name}/version/{self.mod['version']}"
            )
        else:
            api_response = self.__get_latest_version(channel=channel)
        if api_response['version_number'] == "0":
            print("No version of mod for specified version or loader")
            raise SystemExit(0)
        if self.game_version in api_response['game_versions']:
            if ask_user and not ask(
                f"{self.name} will take up: {
                    api_response['files'][0]['size']
                    } bytes. Would you like to install?",
                assume_yes
            ):
                return True
            jar_file = Path(
                self.mod_folder,
                f"{self.name}_version_{api_response['version_number']}.jar"
            )
            response = get(
                api_response['files'][0]['url'],
                stream=True,
                timeout=10,
                headers={'User-Agent': USER_AGENT}
            )
            if response.status_code == 404:
                raise UserWarning("Version file failed to download")
            try:
                hash_sha512 = sha512(usedforsecurity=False)
                with open(jar_file, 'wb') as jar_file:  # Write to the jar file
                    for chunk in response.iter_content(chunk_size=1024):
                        if chunk:
                            jar_file.write(chunk)
                            hash_sha512.update(chunk)
                if not hash_sha512.hexdigest(
                ) == api_response['files'][0]['hashes']['sha512']:
                    raise UserWarning("Hash's do not match")
            except PermissionError as e:
                raise PermissionError(
                    f"No permission to write: {jar_file.name}"
                ) from e
            print(f"\tDownloaded mod at '{jar_file.name}' successfully")
            return True
        return False

    def installed(self, mod_version: str, file_name: Path) -> bool:
        """Use if Mod is already installed"""
        self.mod['version'] = mod_version
        self.mod['file_name'] = file_name
        self.mod['installed'] = True
        if str(file_name).endswith(".jar"):
            self.mod['enabled'] = True

        self.mod['installed'] = True

    def check_update(self, channel: list | None = None) -> dict | bool:
        """Checks for update"""
        if channel is None:
            channel = ['release']
        latest_version = self.__get_latest_version(channel=channel)
        if latest_version['version_number'] > self.mod['version']:
            return latest_version
        return False

    def remove(self) -> bool:
        """Remove a mod"""
        try:
            Path(
                self.mod_folder,
                self.mod['file_name']
            ).unlink()
            self.mod['installed'] = False
            self.mod['version'] = False
        except FileNotFoundError:
            self.mod['installed'] = False
        return True

    def enable(self):
        """Enable the mod"""
        if not self.mod['enabled']:
            replace(
                Path(
                    self.mod_folder,
                    f"{self.name}_version_{self.mod['version']}.jar.disabled"
                ),
                Path(
                    self.mod_folder,
                    f"{self.name}_version_{self.mod['version']}.jar"
                )
            )
            self.mod['enabled'] = True

    def disable(self):
        """Disable mod"""
        if self.mod['enabled']:
            replace(
                Path(
                    self.mod_folder,
                    f"{self.name}_version_{self.mod['version']}.jar"
                ),
                Path(
                    self.mod_folder,
                    f"{self.name}_version_{self.mod['version']}.jar.disabled"
                )
            )
            self.mod['enabled'] = False


class CLI:
    """CLI Commands class"""
    def __init__(self):
        """Init"""
        self.args = {}
        self.mods = {}
        self.channel = ['release']
        self.parser = ArgumentParser(
            usage='%(prog)s [-h] [--mod-dir MOD_DIR] [-v] [-y] [--loader] \
[--game-version] {update,remove,install,list,search,info,enable,disable} ...',
            description=__doc__,
            epilog='Moo...'
        )

    def __update(self):
        """CLI function to update mod"""
        for mod_name, mod_class in self.mods.items():
            updatable = mod_class.check_update(self.args.channel)
            if updatable:
                if ask(
                    f"{
                        mod_name
                    } will take up {
                        mod_class.mod[
                            'file_name'
                        ].stat().st_size - updatable['files'][0]['size']
                    } bytes. Would you like to update?",
                    self.args.yes
                ):
                    try:
                        mod_class.remove()
                    except PermissionError as e:
                        raise PermissionError(
                            "No permission to delete mod file"
                        ) from e
                    mod_class.install(
                        ask_user=False,
                        channel=self.args.channel
                    )
                    print(f"\t{mod_name} successfully updated")
                else:
                    print("\tCanceling")
            else:
                print(f"{mod_name} as latest version")
        return True

    def __remove(self):
        """CLI function to remove mod"""
        try:
            if ask(
                f"Would you like to remove {
                    self.mods[self.args.mod].name
                }? This operation will clear {
                    self.mods[self.args.mod].mod['file_name'].stat().st_size
                } bytes",
                self.args.yes
            ):
                self.mods[self.args.mod].remove()
                print(f"\tMod '{self.args.mod}' successfully deleted")
        except KeyError as e:
            raise KeyError(f"Mod '{self.args.mod}' not installed") from e
        except PermissionError as e:
            raise PermissionError(
                f"No permission to delete '{
                    self.mods[self.args.mod].mod['file_name']
                }'"
            ) from e

    def __install(self):
        """CLI function to install mod"""
        try:
            self.args.mod = self.args.mod.split("=")
            if len(self.args.mod) == 2:
                mod_name = self.args.mod[0]
                mod_version = self.args.mod[1]
            else:
                mod_name = self.args.mod[0]
                mod_version = False
            if mod_name in self.mods:
                raise UserWarning(f"Mod '{self.args.mod}' already installed")
            new_mod = Mod(
                mod_name,
                self.args.mod_dir,
                self.args.game_version,
                self.args.loader
            )
            new_mod.mod['version'] = mod_version
            if new_mod.install(channel=self.args.channel):
                self.mods[mod_name] = new_mod
        except UserWarning as e:
            raise UserWarning(e) from e

    def __list(self):
        """CLI function to list mod"""
        if self.args.enabled:
            filter_for = ['enabled']
        elif self.args.disabled:
            filter_for = ['disabled']
        else:
            filter_for = ['enabled', 'disabled']
        print(
            f"{'Name':<64} {'Version':<32} Enabled\n{'-'*64}|{'-'*32}|{'-'*16}"
        )
        for name, mod in self.mods.items():  # Iterate over all installed mods
            if (
                mod.mod['enabled'] and 'enabled' in filter_for
            ) or (
                not mod.mod['enabled'] and 'disabled' in filter_for
            ):
                print(
                    f"{name:<64} {mod.mod['version']:<32} {
                        'True' if mod.mod['enabled'] else 'False'
                    }"
                )

    def __search(self):
        """CLI function to search mods"""
        facets = f"[[\"categories:{self.args.loader}\"]"
        facets += ",[\"project_type:mod\"]"
        if len(self.args.category):
            for category in self.args.category:
                facets += f",[\"categories:{category}\"]"
        if len(self.args.versions):
            facets += ",["
            for version in self.args.versions:
                facets += f"\"versions:{version}\","
            facets = facets[:-1]
            facets += "]"
        if self.args.server_side:
            facets += f",[\"server_side:{self.args.server_side}\"]"
        if self.args.client_side:
            facets += f",[\"client_side:{self.args.client_side}\"]"
        if self.args.open_source:
            facets += ",[\"open_source:true\"]"
        facets += "]"
        search_parameters = {
            'query': self.args.term,
            'facets': facets,
            'index': self.args.sorting,
            'offset': self.args.offset,
            'limit': self.args.limit
        }
        response = query("search", search_parameters)
        for mod in response['hits']:  # Iterate over and list all the mods
            search = f"{mod['title']}:"
            search += f"\n\tDescription: {mod['description']}"
            search += f"\n\tAuthor: {mod['author']}"
            search += f"\n\tDownloads: {mod['downloads']}"
            search += f"\n\tLatest Version: {mod['latest_version']}"
            print(search)

    def __info(self):
        """CLI function to get info on a mod"""
        try:
            response = query(f"project/{self.args.mod}")
            print(f"{response['slug']}")
            print(f"\tTitle: {response['title']}")
            print(f"\tDescription: {response['description']}")
            print(f"\tClient Side: {response['client_side']}")
            print("Dependency's:")
            dependencies = query(f"project/{self.args.mod}/dependencies")
            dependency_text = ""
            for mod in dependencies['projects']:
                dependency_text += f"""\t{mod['title']}"""
            print(dependency_text)
        except UserWarning as e:
            raise UserWarning(
                f"Mod '{self.args.mod}' does not exist on Modrinth"
            ) from e

    def __enable(self):
        """CLI function to enable mod"""
        try:
            self.mods[self.args.mod].enable()
            print(f"Successfully enabled mod '{self.args.mod}'")
        except KeyError as e:
            raise KeyError(
                f"Mod '{self.args.mod}' not installed so can't enable"
            ) from e

    def __disable(self):
        """CLI function to disable mod"""
        try:
            self.mods[self.args.mod].disable()
            print(f"Successfully disabled mod '{self.args.mod}'")
        except KeyError as e:
            raise KeyError(
                "Mod '{self.args.mod}' not installed so can't disable"
            ) from e

    def __cli_parser(self) -> dict:
        """Parses command line arguments"""
        self.parser.add_argument(
            "--mod-dir",
            default=MOD_DIR,
            help='Path to the Minecraft mods folder'
        )
        self.parser.add_argument(
            "-v",
            "--version",
            help='Display the version',
            action='version',
            version=__version__
        )
        self.parser.add_argument(
            "-y",
            "--yes",
            help='Assume yes',
            action='store_true'
        )
        self.parser.add_argument(
            "--loader",
            default=MOD_LOADER,
            choices=modrinth_data['loaders'],
            help='The mod loader to target for'
        )
        self.parser.add_argument(
            "--game-version",
            default=GAME_VERSION,
            choices=modrinth_data['game_versions'],
            help='The game version to use to install mods'
        )
        subparsers = self.parser.add_subparsers()
        update_parser = subparsers.add_parser("update", help='Update mods')
        update_parser.add_argument(
            "--channel",
            default='release',
            choices=['release', 'beta', 'alpha'],
            help='The channel to get mods from'
        )
        update_parser.set_defaults(func=self.__update)
        remove_parser = subparsers.add_parser("remove", help='Remove a mod')
        remove_parser.add_argument("mod", help='The mod to remove')
        remove_parser.set_defaults(func=self.__remove)
        install_parser = subparsers.add_parser("install", help='Install a mod')
        install_parser.add_argument("mod", help='Install a mod')
        install_parser.add_argument(
            "--channel",
            default='release',
            choices=['release', 'beta', 'alpha'],
            help='The channel to get mods from'
        )
        install_parser.set_defaults(func=self.__install)
        list_parser = subparsers.add_parser("list", help='List mods')
        list_parser_exclusive = list_parser.add_mutually_exclusive_group()
        list_parser_exclusive.add_argument(
            "--enabled",
            action='store_true',
        )
        list_parser_exclusive.add_argument(
            "--disabled",
            action='store_true',
        )
        list_parser.set_defaults(func=self.__list)
        search_parser = subparsers.add_parser("search", help='Search mods')
        search_parser.add_argument("term", help='The term to search for')
        search_parser.add_argument(
            "--offset",
            type=int,
            default=0
        )
        search_parser.add_argument(
            "--sorting",
            choices=['relevance', 'downloads', 'follows', 'newest', 'updated'],
            default='relevance'
        )
        search_parser.add_argument(
            "--category",
            action='append',
            choices=modrinth_data['categories'],
            default=[],
            help='Category(s) to filter for'
        )
        search_parser.add_argument(
            "--limit",
            type=int,
            default=20,
            choices=list(range(1, 101)),
            help='The maximum number of results to return'
        )
        search_parser.add_argument(
            "--versions",
            action='append',
            choices=modrinth_data['game_versions'],
            default=[],
            help='Version(s) to filter for'
        )
        search_parser.add_argument(
            "--server-side",
            choices=['required', 'optional', 'unsupported', 'unknown'],
            default=False,
            help='Filter by server side support'
        )
        search_parser.add_argument(
            "--client-side",
            choices=['required', 'optional', 'unsupported', 'unknown'],
            default=False,
            help='Filter by client side support'
        )
        search_parser.add_argument(
            "--open-source",
            action='store_true',
            help='Filter by open source'
        )
        search_parser.set_defaults(func=self.__search)
        info_parser = subparsers.add_parser("info", help='Get info on a mod')
        info_parser.add_argument("mod", help='Get info on a mod')
        info_parser.set_defaults(func=self.__info)
        enable_parser = subparsers.add_parser("enable", help='Enable a mod')
        enable_parser.add_argument("mod", help='The mod to enable')
        enable_parser.set_defaults(func=self.__enable)
        disable_parser = subparsers.add_parser("disable", help='Disable a mod')
        disable_parser.add_argument("mod", help='The mod to disable')
        disable_parser.set_defaults(func=self.__disable)

        self.args = self.parser.parse_args()  # Parse the arguments

    def cli(self):
        """Runs the CLI"""
        self.__cli_parser()
        print(f"Targeted loader '{self.args.loader}'")
        print(f"Targeted game version '{self.args.game_version}'")
        try:
            try:
                self.mods = list_mods(
                    self.args.mod_dir,
                    self.args.game_version,
                    self.args.loader
                )
            except FileNotFoundError as e:
                raise FileNotFoundError(
                    f"Mod folder '{self.args.mod_dir}' does not exist"
                ) from e
            try:
                if self.args.channel != "release":
                    self.channel.append('beta')
                if self.args.channel == "alpha":
                    self.channel.append('alpha')
            except AttributeError:
                ...
            self.args.func()
            return 0
        except AttributeError:
            self.parser.print_help()
            return 0
        except KeyboardInterrupt:
            print(" pressed, exiting...")  # Print error
            return 130  # Exit

    def cli_easter_egg(self):
        """Easter egg"""
        self.cli()
        print("\n\n\nMCMU unfortunately does not have Super Cow Powers")
