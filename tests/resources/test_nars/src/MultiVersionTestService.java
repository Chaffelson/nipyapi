package nipyapi.test;

import java.util.List;

import org.apache.nifi.components.PropertyDescriptor;
import org.apache.nifi.components.Validator;
import org.apache.nifi.controller.AbstractControllerService;

/** Test-only controller service, installed at two versions to test bundle selection. */
public class MultiVersionTestService extends AbstractControllerService {
    static final PropertyDescriptor GREETING = new PropertyDescriptor.Builder()
            .name("Greeting")
            .description("Any text; used to test property updates.")
            .required(false)
            .addValidator(Validator.VALID)
            .build();

    @Override
    protected List<PropertyDescriptor> getSupportedPropertyDescriptors() {
        return List.of(GREETING);
    }
}
