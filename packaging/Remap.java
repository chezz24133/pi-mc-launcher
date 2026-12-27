import java.nio.file.Path;
import java.util.Map;
import net.fabricmc.mappingio.MappingReader;
import net.fabricmc.mappingio.adapter.MappingNsRenamer;
import net.fabricmc.mappingio.adapter.MappingSourceNsSwitch;
import net.fabricmc.mappingio.tree.MemoryMappingTree;
import net.fabricmc.tinyremapper.OutputConsumerPath;
import net.fabricmc.tinyremapper.TinyRemapper;
import net.fabricmc.tinyremapper.TinyUtils;
import net.fabricmc.tinyremapper.extension.mixin.MixinExtension;

/**
 * Renames the classes in a jar. Before version 26, Minecraft was published with scrambled names ("official"). Mojang's
 * list gives the real ones ("named"), and Fabric mods have to use Fabric's own ("intermediary").
 * Arguments: mojang.txt intermediary.tiny from to input.jar output.jar libraries...
 */
public class Remap {
    public static void main(String[] args) throws Exception {
        MemoryMappingTree names = new MemoryMappingTree();
        MappingReader.read(Path.of(args[1]), names);
        MemoryMappingTree mojang = new MemoryMappingTree();
        MappingReader.read(Path.of(args[0]), new MappingNsRenamer(mojang, Map.of("source", "named", "target", "official")));
        mojang.accept(new MappingSourceNsSwitch(names, "official"));
        TinyRemapper remapper = TinyRemapper.newRemapper()
                .withMappings(TinyUtils.createMappingProvider(names, args[2], args[3]))
                .extension(new MixinExtension())
                .ignoreConflicts(true)
                .build();
        try (OutputConsumerPath out = new OutputConsumerPath.Builder(Path.of(args[5])).build()) {
            remapper.readInputs(Path.of(args[4]));
            for (int i = 6; i < args.length; i++) {
                remapper.readClassPath(Path.of(args[i]));
            }
            remapper.apply(out);
        } finally {
            remapper.finish();
        }
    }
}
